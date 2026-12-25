"""HTTP API for the dashboard. Everything except /health and /auth/login needs a valid token."""
from __future__ import annotations

import logging
import os
import threading
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from nalpha import chain, trial
from nalpha.agents import performance
from nalpha.agents.position_manager import PositionManager
from nalpha.api.auth import current_user, get_db, login
from nalpha.api.clock import keep_time
from nalpha.config import cors_origins, strategy
from nalpha.db import (
    AgentReport,
    BacktestRun,
    Cycle,
    EquitySnapshot,
    OrderRow,
    PositionRow,
    ScreenerRow,
    session,
    utcnow,
)
from nalpha.domain import CREDIT, MULTIPLIER
from nalpha.service import (
    CycleBusy,
    load_portfolio,
    portfolio_greeks,
    run_cycle,
    system_state,
    to_position,
)

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Only Render sets this address, so a local server never starts trading runs by itself."""
    stop = threading.Event()
    if address := os.getenv("RENDER_EXTERNAL_URL"):
        threading.Thread(target=keep_time, args=(address, stop), name="clock", daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Nalpha API", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=cors_origins(), allow_methods=["GET", "POST"],
                   allow_headers=["Authorization", "Content-Type"])
app.add_middleware(GZipMiddleware, minimum_size=2000)


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class Halt(BaseModel):
    halted: bool


@app.get("/health")
def health() -> dict[str, str]:
    running = any(t.name == "clock" for t in threading.enumerate())
    return {"status": "ok", "clock": "on" if running else "off"}


@app.post("/auth/login")
def auth_login(body: Credentials, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    return {"token": login(db, request, body.username, body.password)}


api = APIRouter(dependencies=[Depends(current_user)])


def position_json(row: PositionRow) -> dict[str, Any]:
    p = to_position(row)
    manager, size = PositionManager(strategy()), MULTIPLIER * p.contracts
    stop, target = manager.stop(p), manager.target(p)
    days_left = (p.expiration - utcnow().date()).days if p.status == "open" else None
    return {
        "id": p.id, "symbol": p.symbol, "group": p.group, "strategy": p.strategy,
        "side": "short" if p.strategy in CREDIT else "long", "direction": p.direction,
        "status": p.status, "contracts": p.contracts, "opened_on": p.opened_on, "closed_on": p.closed_on,
        "expiration": p.expiration, "days_left": days_left, "open_cash": p.open_cash, "mark": p.mark,
        "risk": round(p.risk, 2), "max_profit": round(p.max_profit * 100 * p.contracts, 2), "pop": p.pop,
        "take_profit": round(target * size, 2) if target else None,
        "stop_loss": round(stop * size, 2) if stop else None,
        "entry_spot": p.entry_spot, "spot": p.spot, "iv_rank": p.entry_iv_rank, "score": p.score,
        "rolls": p.rolls, "exit_reason": p.exit_reason,
        "pnl": round(p.realized_pnl if p.realized_pnl is not None else p.unrealized_pnl, 2),
        "legs": [{"right": leg.right, "strike": leg.strike, "expiration": leg.expiration,
                  "quantity": leg.quantity} for leg in p.legs],
    }


def cycle_json(cycle: Cycle | None) -> dict[str, Any] | None:
    if cycle is None:
        return None
    return {"id": cycle.id, "day": cycle.day, "status": cycle.status, "trigger": cycle.trigger,
            "broker": cycle.broker, "market_open": cycle.market_open, "started_at": cycle.started_at,
            "finished_at": cycle.finished_at, "error": cycle.error, "summary": cycle.summary}


def report_json(r: AgentReport) -> dict[str, Any]:
    return {"id": r.id, "agent": r.agent, "symbol": r.symbol, "verdict": r.verdict, "score": r.score,
            "reasons": r.reasons, "details": r.details}


@api.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    portfolio, state, config = load_portfolio(db), system_state(db), strategy()
    db.commit()
    snapshots = db.scalars(select(EquitySnapshot).order_by(EquitySnapshot.day)).all()
    base = next((s.benchmark for s in snapshots if s.benchmark), None)
    equity = portfolio.equity
    greeks = portfolio_greeks(portfolio, date.today(), config["pricing"]["risk_free_rate"])
    return {
        "equity": round(equity, 2), "cash": round(portfolio.cash, 2), "starting_cash": state.starting_cash,
        "return_pct": round((equity / state.starting_cash - 1) * 100, 2),
        "drawdown_pct": round(portfolio.drawdown_pct, 2), "halted": state.halted,
        "open_positions": len(portfolio.positions),
        "risk": round(portfolio.risk, 2), "risk_pct": round(portfolio.risk / equity * 100, 1),
        "delta_pct": round(greeks["delta"] / equity * 100, 1), "theta": round(greeks["theta"], 2),
        "vega": round(greeks["vega"], 2), "limits": config["risk"],
        "curve": [{"day": s.day, "nalpha": round((s.equity / state.starting_cash - 1) * 100, 2),
                   "spy": round((s.benchmark / base - 1) * 100, 2) if s.benchmark and base else None}
                  for s in snapshots],
        "last_cycle": cycle_json(db.scalar(select(Cycle).order_by(Cycle.id.desc()).limit(1))),
    }


@api.get("/positions")
def positions(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(PositionRow).options(selectinload(PositionRow.legs))
                      .order_by(PositionRow.id.desc())).all()
    portfolio = load_portfolio(db)
    db.commit()
    base = [{"symbol": h.symbol, "shares": h.shares, "price": h.price, "value": round(h.value, 2),
             "share_pct": round(h.value / portfolio.equity * 100, 1), "pnl": round(h.value - h.cost, 2),
             "rebalanced_on": h.rebalanced_on} for h in portfolio.holdings.values()]
    return {"base": base, "open": [position_json(r) for r in rows if r.status == "open"],
            "closed": [position_json(r) for r in rows if r.status == "closed"][:200],
            "performance": performance.review(to_position(r) for r in rows)}


@api.get("/orders")
def orders(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(OrderRow).order_by(OrderRow.id.desc()).limit(200))
    return [{"id": o.id, "symbol": o.symbol, "kind": o.kind, "status": o.status, "contracts": o.contracts,
             "net": o.net, "commission": o.commission, "legs": o.legs, "note": o.note,
             "created_at": o.created_at} for o in rows]


@api.get("/cycles")
def cycles(db: Session = Depends(get_db)) -> list[dict[str, Any] | None]:
    return [cycle_json(c) for c in db.scalars(select(Cycle).order_by(Cycle.id.desc()).limit(60))]


@api.get("/cycles/{cycle_id}")
def cycle(cycle_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    found = db.get(Cycle, cycle_id)
    if found is None:
        raise HTTPException(404, "No such cycle")
    return {"cycle": cycle_json(found), "reports": [report_json(r) for r in found.reports]}


@api.get("/scanner")
def scanner(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Everything the agents said about each symbol in the latest cycle that scanned the market."""
    latest = db.scalar(select(func.max(AgentReport.cycle_id)).where(AgentReport.agent == "screener"))
    if latest is None:
        return {"cycle": None, "symbols": []}
    grouped: dict[str, dict[str, Any]] = {}
    for r in db.scalars(select(AgentReport).where(AgentReport.cycle_id == latest).order_by(AgentReport.id)):
        if r.symbol:
            grouped.setdefault(r.symbol, {})[r.agent] = report_json(r)
    universe = strategy()["universe"]
    return {"cycle": cycle_json(db.get(Cycle, latest)),
            "symbols": [{"symbol": s, "group": universe.get(s, {}).get("group"), "agents": agents}
                        for s, agents in grouped.items() if "screener" in agents]}


def stored_runs(db: Session, bots: bool) -> list[dict[str, Any]]:
    return [{"id": b.id, "name": b.name, "created_at": b.created_at, "results": b.results}
            for b in db.scalars(select(BacktestRun).order_by(BacktestRun.id))
            if (b.results.get("kind") == "bot") == bots]


@api.get("/backtests")
def backtests(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return stored_runs(db, bots=False)


@api.get("/bots")
def bots(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return stored_runs(db, bots=True)


@api.get("/trial")
def bot_trial(db: Session = Depends(get_db)) -> dict[str, Any]:
    return trial.summary(db)


@api.get("/screener")
def screener(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Every symbol with its newest numbers, for decisions the owner makes alone."""
    found = db.execute(select(ScreenerRow.row, ScreenerRow.priced_at, ScreenerRow.source)
                       .where(ScreenerRow.priced_at.is_not(None)).order_by(ScreenerRow.symbol)).all()
    newest = max((f.priced_at for f in found), default=None)
    source = Counter(f.source for f in found).most_common(1)[0][0] if found else None
    return {"updated_at": newest, "source": source, "rows": [f.row for f in found]}


@api.get("/options/{symbol}")
def option_dates(symbol: str) -> list[str]:
    try:
        return chain.expirations(symbol)
    except chain.NoOptions as error:
        raise HTTPException(404, str(error)) from error


@api.get("/options/{symbol}/{expiration}")
def option_board(symbol: str, expiration: date) -> dict[str, Any]:
    try:
        return chain.board(symbol, expiration)
    except chain.NoOptions as error:
        raise HTTPException(404, str(error)) from error


@api.get("/strategy")
def strategy_config() -> dict[str, Any]:
    return strategy()


def _cycle_job() -> None:
    try:
        with session() as db:
            run_cycle(db, "api")
    except CycleBusy:
        log.info("Skipped: a cycle is already running")
    except Exception:
        log.exception("Cycle failed")


@api.post("/cycles", status_code=202)
def start_cycle(tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, str]:
    if db.scalar(select(Cycle.id).where(Cycle.status == "running")):
        raise HTTPException(409, "A cycle is already running")
    tasks.add_task(_cycle_job)
    return {"status": "started"}


@api.post("/halt")
def halt(body: Halt, db: Session = Depends(get_db)) -> dict[str, bool]:
    state = system_state(db)
    state.halted = body.halted
    db.commit()
    return {"halted": state.halted}


app.include_router(api)
