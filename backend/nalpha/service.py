"""Connects the engine to the database: load state, run one cycle, save everything."""
from __future__ import annotations

import logging
import os
from collections import Counter
from datetime import date, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from nalpha.agents.portfolio_manager import CycleResult, PortfolioManager
from nalpha.agents.risk import beta_delta
from nalpha.broker.simulator import Broker, SimulatorBroker
from nalpha.config import method_version, strategy
from nalpha.data.market import Market
from nalpha.data.yahoo import YahooMarket
from nalpha.db import (
    AgentReport,
    Cycle,
    EquitySnapshot,
    HoldingRow,
    IvHistory,
    OptionPrices,
    OrderRow,
    PositionLeg,
    PositionRow,
    SystemState,
    utcnow,
)
from nalpha.domain import MULTIPLIER, Holding, Leg, Portfolio, Position
from nalpha.quant import black_scholes as bs

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=30)
RECORDED_DAYS = (1, 7, 14, 30, 45)   # the listed expiration nearest to each is saved
RECORDED_RANGE = (0.85, 1.05)         # strikes as a share of the price
FIELDS = ("symbol", "group", "strategy", "direction", "contracts", "opened_on", "open_cash", "max_profit",
          "max_loss", "pop", "entry_spot", "entry_iv", "entry_iv_rank", "beta", "score", "commissions", "rolls",
          "mark", "spot", "status", "closed_on", "exit_reason", "realized_pnl")

HOLDING_FIELDS = ("symbol", "shares", "cost", "price", "beta", "rebalanced_on", "dividends_to")


class CycleBusy(Exception):
    """Another cycle is running."""


def system_state(db: Session) -> SystemState:
    state = db.get(SystemState, 1)
    if state is None:
        cash = float(strategy()["execution"]["starting_cash"])
        state = SystemState(id=1, starting_cash=cash, cash=cash, peak_equity=cash, halted=False)
        db.add(state)
        db.flush()
    return state


def to_position(row: PositionRow) -> Position:
    legs = [Leg(leg.right, leg.strike, leg.expiration, leg.quantity, leg.iv) for leg in row.legs]
    return Position(legs=legs, id=row.id, **{name: getattr(row, name) for name in FIELDS})


def load_portfolio(db: Session) -> Portfolio:
    state = system_state(db)
    rows = db.scalars(select(PositionRow).where(PositionRow.status == "open").order_by(PositionRow.id)
                      .options(selectinload(PositionRow.legs)))
    holdings = {h.symbol: Holding(**{name: getattr(h, name) for name in HOLDING_FIELDS})
                for h in db.scalars(select(HoldingRow).order_by(HoldingRow.symbol))}
    return Portfolio(state.cash, state.peak_equity, [to_position(r) for r in rows], state.halted, holdings)


def save_position(db: Session, position: Position) -> PositionRow:
    row = db.get(PositionRow, position.id) if position.id else None
    if row is None:
        row = PositionRow()
        db.add(row)
    for name in FIELDS:
        setattr(row, name, getattr(position, name))
    if [(leg.right, leg.strike, leg.expiration, leg.quantity) for leg in row.legs] != [
            (leg.right, leg.strike, leg.expiration, leg.quantity) for leg in position.legs]:
        row.legs = [PositionLeg() for _ in position.legs]
    for stored, leg in zip(row.legs, position.legs, strict=True):
        stored.right, stored.strike, stored.expiration = leg.right, leg.strike, leg.expiration
        stored.quantity, stored.iv = leg.quantity, leg.iv
    db.flush()
    position.id = row.id
    return row


def iv_histories(db: Session, today: date) -> dict[str, np.ndarray]:
    rows = db.execute(select(IvHistory.symbol, IvHistory.iv)
                      .where(IvHistory.day >= today - timedelta(days=366), IvHistory.day < today)
                      .order_by(IvHistory.symbol, IvHistory.day))
    series: dict[str, list[float]] = {}
    for symbol, iv in rows:
        series.setdefault(symbol, []).append(iv)
    return {symbol: np.array(values) for symbol, values in series.items()}


def store_iv(db: Session, values: dict[str, dict[date, float]], source: str) -> int:
    """Add missing days. A broker value is never replaced by our own estimate."""
    added = 0
    for symbol, series in values.items():
        known = set(db.scalars(select(IvHistory.day).where(IvHistory.symbol == symbol)))
        fresh = [IvHistory(symbol=symbol, day=d, iv=v, source=source) for d, v in series.items() if d not in known]
        db.add_all(fresh)
        added += len(fresh)
    db.flush()
    return added


def portfolio_greeks(portfolio: Portfolio, today: date, rate: float) -> dict[str, float]:
    theta = vega = 0.0
    for p in portfolio.positions:
        for leg in p.legs:
            g = bs.greeks(leg.right, p.spot, leg.strike, max((leg.expiration - today).days, 0) / 365, leg.iv, rate)
            theta += g["theta"] * leg.quantity * MULTIPLIER * p.contracts
            vega += g["vega"] * leg.quantity * MULTIPLIER * p.contracts
    return {"delta": sum(beta_delta(p, today, rate) for p in portfolio.positions), "theta": theta, "vega": vega}


def make_broker(config: dict[str, Any]) -> Broker:
    choice = os.getenv("EXECUTION_BROKER", "simulator").strip().lower()
    if choice == "simulator":
        return SimulatorBroker(config)
    if choice == "ibkr_paper":
        from nalpha.broker.ibkr import IbkrPaperBroker
        return IbkrPaperBroker(config)
    raise RuntimeError(f"Unknown EXECUTION_BROKER: {choice}")


def begin(db: Session, trigger: str, broker: str) -> Cycle:
    """Claim the single running slot. The unique index makes this safe between machines."""
    db.execute(update(Cycle).where(Cycle.status == "running", Cycle.started_at < utcnow() - STALE_AFTER)
               .values(status="failed", error="Timed out", finished_at=utcnow()))
    cycle = Cycle(day=utcnow().date(), status="running", trigger=trigger, broker=broker, summary={})
    db.add(cycle)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CycleBusy("A cycle is already running") from None
    return cycle


def save(db: Session, cycle: Cycle, portfolio: Portfolio, result: CycleResult, market: Market) -> None:
    for order in result.orders:
        row = save_position(db, order.position) if order.position.status != "cancelled" else None
        db.add(OrderRow(cycle_id=cycle.id, position_id=row.id if row else None, symbol=order.position.symbol,
                        kind=order.kind, status=order.status, contracts=order.contracts, net=order.net,
                        commission=order.commission, legs=order.legs, note=order.note[:200]))
    for position in portfolio.positions:
        save_position(db, position)
    for trade in result.fund_trades:  # contracts holds the number of shares
        db.add(OrderRow(cycle_id=cycle.id, symbol=trade.symbol, kind="buy" if trade.shares > 0 else "sell",
                        status="filled", contracts=abs(trade.shares),
                        net=-trade.price if trade.shares > 0 else trade.price, commission=trade.cost, legs=[]))
    for holding in portfolio.holdings.values():
        db.merge(HoldingRow(**{name: getattr(holding, name) for name in HOLDING_FIELDS}))
    db.add_all(AgentReport(cycle_id=cycle.id, agent=r.agent, symbol=r.subject, verdict=r.verdict, score=r.score,
                           reasons=r.reasons, details=r.details) for r in result.reports)
    state = system_state(db)
    state.cash, state.peak_equity = portfolio.cash, portfolio.peak_equity

    if market.is_open:
        greeks = portfolio_greeks(portfolio, market.today, market.rate)
        db.merge(EquitySnapshot(day=market.today, equity=portfolio.equity, cash=portfolio.cash,
                                risk=portfolio.risk, benchmark=market.spot(strategy()["benchmark"]), **greeks))
        measured = {s: {market.today: v} for s in strategy()["universe"] if (v := market.iv(s))}
        store_iv(db, measured, "chain")
    cycle.day, cycle.market_open = market.today, market.is_open
    cycle.status, cycle.finished_at = "done", utcnow()
    filled = Counter(o.kind for o in result.orders if o.status == "filled")
    cycle.summary = {"opened": filled["open"], "closed": filled["close"] + filled["settle"],
                     "rolled": filled["roll"],
                     "candidates": sum(r.verdict == "candidate" for r in result.reports),
                     "vetoed": sum(r.verdict == "vetoed" for r in result.reports), "method": method_version()}
    db.commit()


def store_option_prices(db: Session, symbol: str, market: Market) -> int:
    """Keep the latest real quotes of the day. Returns the number of expirations saved."""
    upcoming = [e for e in market.expirations(symbol) if e > market.today]
    spot = market.spot(symbol)
    if not market.is_open or not upcoming or not spot:
        return 0
    chosen = {min(upcoming, key=lambda e: abs((e - market.today).days - days)) for days in RECORDED_DAYS}
    saved = 0
    for expiration in sorted(chosen):
        quotes = [[q.right, q.strike, q.bid, q.ask, round(q.iv, 4)] for q in market.quotes(symbol, expiration)
                  if RECORDED_RANGE[0] <= q.strike / spot <= RECORDED_RANGE[1]]
        if quotes:
            db.merge(OptionPrices(symbol=symbol, day=market.today, expiration=expiration, taken_at=utcnow(),
                                  spot=spot, quotes=quotes))
            saved += 1
    db.commit()
    return saved


def run_cycle(db: Session, trigger: str, market: Market | None = None, broker: Broker | None = None) -> Cycle:
    config = strategy()
    broker = broker or make_broker(config)
    cycle = begin(db, trigger, broker.name)
    try:
        portfolio = load_portfolio(db)
        if market is None:
            market = YahooMarket(list(config["universe"]), iv_histories(db, utcnow().date()), config["benchmark"],
                                 config["pricing"]["risk_free_rate"])
        opened = db.query(PositionRow).filter(PositionRow.opened_on == market.today).count()
        closed = frozenset(db.scalars(select(PositionRow.symbol).where(PositionRow.closed_on == market.today)))
        result = PortfolioManager(config, broker).run(market, portfolio, opened, closed)
        save(db, cycle, portfolio, result, market)
    except Exception as error:
        db.rollback()
        db.execute(update(Cycle).where(Cycle.id == cycle.id)
                   .values(status="failed", error=type(error).__name__, finished_at=utcnow()))
        db.commit()
        raise
    try:
        store_option_prices(db, config["benchmark"], market)
    except Exception as error:  # research data must never fail a trading run
        db.rollback()
        log.warning("Option prices were not saved (%s)", type(error).__name__)
    return cycle
