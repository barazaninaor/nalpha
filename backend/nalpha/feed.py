"""What the Calculator gets from TWS: the owner's account, and quotes with Greeks for the legs of one trade.

TWS runs on the owner's computer and the site in the cloud, so they meet in the database. The site writes down
which legs it needs, `nalpha.live` answers while TWS is open, and the site reads the answer. Nothing here can
send an order. Those are in `nalpha.orders`.
"""
from __future__ import annotations

import os
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nalpha.config import screener_symbols, strategy
from nalpha.db import ExecutionRow, FeedRow, OwnerSnapshot, ScreenerRow, session

ACCOUNT, ALIVE, POSITIONS = "account", "alive", "positions"
NEW_YORK = ZoneInfo("America/New_York")
ONLINE = timedelta(seconds=90)   # TWS counts as connected this long after its last sign of life
FRESH = timedelta(seconds=60)    # an older answer is requested again
FORGET = timedelta(minutes=5)    # a question nobody answered
SETTLE = 10                      # the most seconds to wait for the prices of one trade
LEG = re.compile(r"[CP]\d{1,5}(\.\d{1,3})?")


def utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)  # SQLite drops the time zone


def put(db: Session, key: str, data: dict[str, Any], now: datetime) -> None:
    row = db.get(FeedRow, key) or FeedRow(key=key)
    row.answered_at, row.data = now, data
    db.add(row)


# For the site

def account(db: Session, now: datetime) -> dict[str, Any]:
    alive, stored = db.get(FeedRow, ALIVE), db.get(FeedRow, ACCOUNT)
    return {"connected": bool(alive and alive.answered_at and now - utc(alive.answered_at) < ONLINE),
            "orders": bool(alive and alive.data.get("orders")),
            "account": stored and stored.data | {"at": utc(stored.answered_at).isoformat()}}


def quotes(db: Session, symbol: str, expiration: date, legs: str, now: datetime) -> dict[str, Any]:
    """The newest answer. Asks TWS for a new one when there is none or it is old."""
    wanted = sorted(set(legs.split(",")))
    if symbol not in screener_symbols() or len(wanted) > 4 or not all(LEG.fullmatch(w) for w in wanted):
        raise ValueError("These legs are not valid")
    if not account(db, now)["connected"]:
        return {"status": "offline", "data": None}
    key = f"{symbol}|{expiration.isoformat()}|{','.join(wanted)}"
    row = db.get(FeedRow, key)
    answered = row and row.answered_at and utc(row.answered_at)
    if answered and now - answered < FRESH:
        return {"status": "ready", "data": row.data | {"at": answered.isoformat()}}
    if row is None or row.asked_at is None:
        db.add(row := row or FeedRow(key=key, data={}))
        row.asked_at = now
        db.commit()
    return {"status": "waiting", "data": None}


# For the owner's computer

def clean(value: Any) -> float | None:
    """TWS writes -1, 0, NaN or a huge number when it has nothing."""
    return round(float(value), 4) if value is not None and 0 < value < 1e9 else None


def _dollars(ib: Any, name: str) -> dict[str, float]:
    """Account totals in dollars, also when the account is kept in another currency."""
    values = ib.accountValues(name)
    rate = next((float(v.value) for v in values if v.tag == "ExchangeRate" and v.currency == "USD"), None)
    wanted, found = ("NetLiquidation", "TotalCashValue", "AvailableFunds"), {}
    for value in values:
        if value.tag in wanted and value.currency not in ("", "BASE"):
            if value.currency == "USD":
                found[value.tag] = float(value.value)
            elif rate:
                found.setdefault(value.tag, float(value.value) / rate)
    return found


def risk(positions: list[Any]) -> tuple[float, list[str]]:
    """The most that the open option trades can lose, in dollars, and symbols whose loss has no limit.
    A short call covered by shares counts as part of the shares, which are not a trade with a limited loss."""
    groups: dict[tuple[str, str], list[Any]] = {}
    shares: dict[str, float] = {}
    for p in positions:
        if p.contract.secType == "OPT":
            groups.setdefault((p.contract.symbol, p.contract.lastTradeDateOrContractMonth), []).append(p)
        elif p.contract.secType == "STK":
            shares[p.contract.symbol] = shares.get(p.contract.symbol, 0) + p.position
    total, unlimited = 0.0, set()
    for (symbol, _), legs in sorted(groups.items(), key=lambda item: item[0]):
        cost = sum(p.position * p.avgCost for p in legs)
        size = [(p.contract.right[0], p.contract.strike, p.position * float(p.contract.multiplier or 100))
                for p in legs]
        naked = -sum(n for right, _, n in size if right == "C")
        if naked > 0:
            if shares.get(symbol, 0) < naked:
                unlimited.add(symbol)
                continue
            shares[symbol] -= naked
            size.append(("C", max(k for right, k, n in size if right == "C" and n < 0), naked))
        ends = [0.0, *(strike for _, strike, _ in size)]
        worst = min(sum(n * max(end - k if right == "C" else k - end, 0) for right, k, n in size) for end in ends)
        total += max(cost - worst, 0)
    return round(total, 2), sorted(unlimited)


def orders_allowed(ib: Any) -> bool:
    """Whether TWS has exactly the paper account in IB_ACCOUNT open. `nalpha.orders` checks it again."""
    name = os.getenv("IB_ACCOUNT", "").strip()
    return name.upper().startswith("D") and list(ib.managedAccounts()) == [name]


def read_account(ib: Any) -> dict[str, Any] | None:
    """Only the account named in IB_READ_ACCOUNT. Any other account open in TWS is left alone."""
    name = os.getenv("IB_READ_ACCOUNT", "").strip()
    if not name or list(ib.managedAccounts()) != [name]:
        return None
    totals = _dollars(ib, name)
    if not totals.get("NetLiquidation"):
        return None
    positions = ib.positions(name)
    at_risk, unlimited = risk(positions)
    cash = totals.get("TotalCashValue", 0.0)
    return {"size": round(totals["NetLiquidation"], 2), "cash": round(cash, 2),
            "free": round(max(min(cash, totals.get("AvailableFunds", cash)), 0), 2),
            "at_risk": at_risk, "unlimited": unlimited, "positions": len([p for p in positions if p.position]),
            "paper": name.upper().startswith("D")}


def _day(text: str) -> date | None:
    return datetime.strptime(text[:8], "%Y%m%d").date() if len(text or "") >= 8 else None


def day_of(contract: Any) -> date | None:
    return _day(contract.lastTradeDateOrContractMonth)


def read_positions(ib: Any) -> list[dict[str, Any]]:
    """Every open position with IBKR's own price and result. Only options and shares in dollars."""
    found = []
    for item in ib.portfolio(os.getenv("IB_READ_ACCOUNT", "").strip()):
        c = item.contract
        if not item.position or c.currency != "USD" or c.secType not in ("OPT", "STK"):
            continue
        option = c.secType == "OPT"
        expiration = _day(c.lastTradeDateOrContractMonth) if option else None
        found.append({"symbol": c.symbol, "right": c.right[0] if option else "",
                      "strike": float(c.strike) if option else 0.0,
                      "expiration": expiration.isoformat() if expiration else None,
                      "multiplier": int(float(c.multiplier or 100)) if option else 1,
                      "quantity": float(item.position), "price": clean(item.marketPrice),
                      "value": round(float(item.marketValue or 0), 2),
                      "cost": round(float(item.averageCost or 0), 4),  # for one contract or share, fees included
                      "pnl": round(float(item.unrealizedPNL or 0), 2)})
    return found


def save_fills(db: Session, fills: list[Any]) -> int:
    """Keeps every fill of the account. TWS shows only recent ones, so they are copied each time."""
    name, saved = os.getenv("IB_READ_ACCOUNT", "").strip(), 0
    for fill in fills:
        c, e = fill.contract, fill.execution
        # A combination is reported as a whole and again leg by leg. Only the legs are kept.
        if e.acctNumber != name or c.secType not in ("OPT", "STK") or c.currency != "USD":
            continue
        option, key = c.secType == "OPT", e.execId.rsplit(".", 1)[0]
        report = fill.commissionReport
        fee = abs(float(getattr(report, "commissionAndFees", 0) or getattr(report, "commission", 0) or 0))
        row = db.get(ExecutionRow, key)
        if row is None:
            db.add(row := ExecutionRow(id=key, fee=0, realized=0))
            saved += 1
        row.order_id, row.ref, row.at, row.symbol = str(e.permId), e.orderRef or "", e.time, c.symbol
        row.right, row.strike = (c.right[0], float(c.strike)) if option else ("", 0.0)
        row.expiration = _day(c.lastTradeDateOrContractMonth) if option else None
        row.multiplier = int(float(c.multiplier or 100)) if option else 1
        row.quantity = int(e.shares) * (1 if e.side == "BOT" else -1)
        row.price = float(e.price)
        realized = float(getattr(report, "realizedPNL", 0) or 0)
        # Both arrive a moment after the fill. Until then TWS sends nothing, or a huge number.
        row.fee = fee if 0 < fee < 1e6 else row.fee
        row.realized = realized if 0 < abs(realized) < 1e12 else row.realized
    return saved


def save_snapshot(db: Session, found: dict[str, Any], now: datetime) -> None:
    """One row a day. The last one of the day stays."""
    day = now.astimezone(NEW_YORK).date()
    row = db.get(OwnerSnapshot, day) or OwnerSnapshot(day=day)
    spy = db.get(ScreenerRow, strategy()["benchmark"])
    row.size, row.cash, row.at_risk = found["size"], found["cash"], found["at_risk"]
    row.benchmark = spy.row.get("last") if spy else None
    db.add(row)


def read_legs(ib: Any, symbol: str, expiration: str, legs: list[str]) -> dict[str, Any]:
    """Prices and Greeks of up to four options, and the stock price that TWS used for the Greeks."""
    from ib_async import Option
    options = {leg: Option(symbol, expiration.replace("-", ""), float(leg[1:]), leg[0], "SMART",
                           currency="USD") for leg in legs}
    ib.qualifyContracts(*options.values())
    options = {leg: option for leg, option in options.items() if option.conId}
    ib.reqMarketDataType(4)  # live, or else 15 minutes late, or the last ones of a closed market
    tickers = {leg: ib.reqMktData(option, "", False, False) for leg, option in options.items()}
    try:
        for _ in range(SETTLE):
            ib.sleep(1)
            if all(clean(t.bid) and clean(t.ask) and t.modelGreeks for t in tickers.values()):
                break
    finally:
        for option in options.values():
            ib.cancelMktData(option)
        ib.reqMarketDataType(1)
    found, spot = {}, None
    for leg, ticker in tickers.items():
        bid, ask, greeks = clean(ticker.bid), clean(ticker.ask), ticker.modelGreeks
        spot = spot or (clean(greeks.undPrice) if greeks else None)
        numbers = {name: round(value, 4) for name in ("delta", "gamma", "theta", "vega")
                   if greeks and (value := getattr(greeks, name)) is not None and abs(value) < 1e6}
        if (bid and ask and bid <= ask) or numbers:
            found[leg] = {"bid": bid, "ask": ask, "iv": clean(greeks.impliedVol) if greeks else None, **numbers}
    return {"spot": spot, "legs": found,
            "live": bool(tickers) and all(t.marketDataType == 1 for t in tickers.values())}


def serve(ib: Any, now: datetime, with_account: bool) -> int:
    """Answers the waiting questions. The account is refreshed about twice a minute."""
    with session() as db:
        if with_account:
            put(db, ALIVE, {"orders": orders_allowed(ib)}, now)
            if found := read_account(ib):
                put(db, ACCOUNT, found, now)
                put(db, POSITIONS, {"items": read_positions(ib)}, now)
                save_fills(db, ib.reqExecutions())
                save_snapshot(db, found, now)
            db.execute(delete(FeedRow).where(FeedRow.key.contains("|"), FeedRow.asked_at < now - FORGET))
            db.execute(delete(FeedRow).where(FeedRow.key.contains("|"), FeedRow.asked_at.is_(None),
                                             FeedRow.answered_at < now - FORGET))
            db.commit()
        waiting = [row.key for row in db.scalars(select(FeedRow).where(FeedRow.asked_at.is_not(None)))]
    for key in waiting:
        symbol, expiration, legs = key.split("|")
        found = read_legs(ib, symbol, expiration, legs.split(","))
        with session() as db:
            put(db, key, found, datetime.now(UTC))
            db.get(FeedRow, key).asked_at = None
            db.commit()
    return len(waiting)
