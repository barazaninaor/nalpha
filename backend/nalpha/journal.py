"""The owner's transactions: every trade from IBKR, from the site, and written down by hand or from a picture.

One order can reach this list in more than one way, so each is counted once. Fills copied from TWS are the truth.
An order sent from the site takes its price and fees from them, and a trade that was written down is joined to the
fills with the same contracts on about the same day. Results are never stored: they are worked out from the list.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from math import gcd, inf
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nalpha.db import ExecutionRow, JournalRow, NoteRow, OrderTicket
from nalpha.feed import NEW_YORK, utc

Key = tuple[str, float]  # right and strike. Shares have an empty right
NEAR = timedelta(days=1)
FEE = 0.65
SHAPES = {
    (("P", 1), ("P", -1)): "bull_put", (("C", -1), ("C", 1)): "bear_call",
    (("P", 1), ("P", -1), ("C", -1), ("C", 1)): "iron_condor",
    (("C", 1), ("C", -1)): "call_debit", (("P", -1), ("P", 1)): "put_debit",
    (("C", 1),): "long_call", (("P", 1),): "long_put", (("C", -1),): "short_call", (("P", -1),): "short_put",
}


def shape(held: dict[Key, float]) -> str:
    """The name of a strategy from its contracts."""
    legs = sorted(((k, r, q) for (r, k), q in held.items() if q), key=lambda leg: (leg[0], leg[1] == "C"))
    if not legs:
        return "none"
    if all(right == "" for _, right, _ in legs):
        return "shares"
    if len({abs(q) for *_, q in legs}) == 1 and len(legs) <= 4:
        name = SHAPES.get(tuple((right, 1 if q > 0 else -1) for _, right, q in legs), "custom")
        return "iron_butterfly" if name == "iron_condor" and legs[1][0] == legs[2][0] else name
    return "custom"


def extremes(held: dict[Key, float], cash: float, multiplier: int = 100) -> tuple[float, float]:
    """(maximum profit, maximum loss) in dollars at expiration. Infinite when there is no limit."""
    slope = sum(q for (right, _), q in held.items() if right != "P") * multiplier
    ends = [result_at(held, cash, end, multiplier) for end in (0.0, *(k for _, k in held))]
    return (inf if slope > 0 else max(ends)), (inf if slope < 0 else -min(ends))


def result_at(held: dict[Key, float], cash: float, price: float, multiplier: int = 100) -> float:
    return cash + multiplier * sum(
        q * (max(price - k, 0) if right == "C" else max(k - price, 0) if right == "P" else price)
        for (right, k), q in held.items())


@dataclass
class Deal:
    """One order. Quantities are positive when bought, and cash is positive when received."""
    id: str
    at: datetime
    source: str  # ibkr, site, screenshot or manual
    symbol: str
    expiration: date | None
    legs: dict[Key, int]
    cash: float
    fees: float
    status: str = "filled"
    confirmed: bool = False  # IBKR reported it
    multiplier: int = 100
    prices: dict[Key, float] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    action: str = ""
    result: float | None = None
    realized: float = 0  # IBKR's own result, when a fill closed something

    @property
    def contracts(self) -> int:
        return gcd(*(abs(q) for q in self.legs.values())) or 1

    @property
    def counted(self) -> bool:
        return self.status in ("filled", "partial")


def _from_fills(rows: list[ExecutionRow]) -> list[Deal]:
    """One deal for each symbol and expiration of an order."""
    groups: dict[tuple[str, str, date | None], list[ExecutionRow]] = defaultdict(list)
    for row in rows:
        groups[(row.order_id, row.symbol, row.expiration)].append(row)
    deals = []
    for (order, symbol, expiration), fills in groups.items():
        legs, paid = defaultdict(int), defaultdict(float)
        for f in fills:
            legs[(f.right, f.strike)] += f.quantity
            paid[(f.right, f.strike)] += f.quantity * f.price
        several = sum(1 for o, *_ in groups if o == order) > 1
        deals.append(Deal(
            id=f"tws-{order}" + (f"-{expiration or symbol}" if several else ""),
            at=min(utc(f.at) for f in fills), source="ibkr", symbol=symbol, expiration=expiration,
            legs={k: q for k, q in legs.items() if q},
            cash=-sum(f.quantity * f.price * f.multiplier for f in fills),
            fees=sum(f.fee for f in fills), confirmed=True, multiplier=fills[0].multiplier,
            prices={k: round(paid[k] / q, 4) for k, q in legs.items() if q}, extra={"ref": fills[0].ref},
            realized=sum(f.realized for f in fills)))
    return deals


def _signed(data: dict[str, Any], contracts: int) -> dict[Key, int]:
    return {(leg["right"], float(leg["strike"])): leg["side"] * contracts for leg in data["legs"]}


def _from_ticket(order: OrderTicket) -> Deal:
    data, done = order.data, order.filled
    status = order.status if not done else "filled" if done >= data["contracts"] else "partial"
    count = done or data["contracts"]
    price = order.price if done and order.price is not None else data["limit"]
    return Deal(id=order.id, at=utc(order.created_at), source="site", symbol=data["symbol"],
                expiration=date.fromisoformat(data["expiration"]), legs=_signed(data, count),
                cash=price * 100 * count, fees=FEE * len(data["legs"]) * count if done else 0, status=status,
                extra={"context": data.get("context"), "message": order.message, "cancel": order.cancel,
                       "wanted": data["contracts"], "closing": data.get("closing")})


def _from_journal(row: JournalRow) -> Deal:
    data = row.data
    count = data["contracts"]
    day = date.fromisoformat(data["traded_on"])
    # Noon in New York. A trade written down on its own day keeps the order in which it was entered.
    created = utc(row.created_at)
    same_day = created.astimezone(NEW_YORK).date() == day
    at = created if same_day else datetime(day.year, day.month, day.day, 17, tzinfo=UTC)
    return Deal(id=row.id, at=at, source=row.source, symbol=data["symbol"],
                expiration=date.fromisoformat(data["expiration"]), legs=_signed(data, count),
                cash=data["price"] * 100 * count, fees=data["fees"],
                prices={(leg["right"], float(leg["strike"])): leg["price"] for leg in data["legs"]
                        if leg.get("price") is not None},
                extra={"context": data.get("context"), "entry": data})


def join(fills: list[Deal], tickets: list[Deal], written: list[Deal]) -> list[Deal]:
    """All deals, each of them once."""
    by_ref = {deal.extra["ref"]: deal for deal in fills if deal.extra["ref"]}
    result, used = [], set()
    for deal in tickets:
        if real := by_ref.get(deal.id):
            used.add(real.id)
            deal.legs, deal.cash, deal.fees, deal.prices = real.legs, real.cash, real.fees, real.prices
            deal.realized, deal.confirmed, deal.at = real.realized, True, real.at
            deal.status = "filled" if real.contracts >= deal.extra["wanted"] else "partial"
        result.append(deal)
    free = [d for d in [*(f for f in fills if f.id not in used), *(d for d in result if d.counted)]]
    for deal in sorted(written, key=lambda d: d.at):
        same = [d for d in free if (d.symbol, d.expiration, d.legs) == (deal.symbol, deal.expiration, deal.legs)
                and abs(d.at.astimezone(NEW_YORK).date() - deal.at.astimezone(NEW_YORK).date()) <= NEAR]
        if same:
            real = min(same, key=lambda d: abs(d.at - deal.at))
            free.remove(real)
            if real.source == "site":
                deal.status = "duplicate"  # already in the list as the order that the site sent
            else:
                used.add(real.id)
                deal.cash, deal.fees, deal.prices = real.cash, real.fees, real.prices
                deal.realized, deal.confirmed, deal.at = real.realized, True, real.at
        result.append(deal)
    return sorted([*result, *(f for f in fills if f.id not in used)], key=lambda d: d.at)


@dataclass
class Trade:
    """Everything between opening a symbol and expiration from nothing, and holding nothing of it again."""
    symbol: str
    expiration: date | None
    opened_at: datetime
    strategy: str = "custom"
    multiplier: int = 100
    held: dict[Key, float] = field(default_factory=dict)
    cash: float = 0
    fees: float = 0
    contracts: int = 0
    risk: float = 0
    closed_at: datetime | None = None
    reason: str = ""
    known: bool = True  # False when it expired and the price of that day could not be found
    deals: list[str] = field(default_factory=list)

    @property
    def result(self) -> float:
        return self.cash - self.fees


def ledger(deals: Iterable[Deal], today: date,
           close_of: Callable[[str, date], float | None]) -> tuple[list[Trade], list[Trade]]:
    """(closed trades, open trades). Also marks what each deal did, and the result of one that ended a trade."""
    running: dict[tuple[str, date | None], Trade] = {}
    closed: list[Trade] = []

    def settle(until: date) -> None:
        for key in [k for k in running if k[1] is not None and k[1] < until]:
            trade = running.pop(key)
            price = close_of(trade.symbol, key[1])
            trade.known, trade.reason = price is not None, "Expired"
            if price is not None:
                trade.cash = result_at(trade.held, trade.cash, price, trade.multiplier)
            trade.closed_at = datetime(key[1].year, key[1].month, key[1].day, 21, tzinfo=UTC)
            trade.held = {}
            closed.append(trade)

    for deal in deals:
        if not deal.counted:
            continue
        settle(deal.at.astimezone(NEW_YORK).date())
        key = (deal.symbol, deal.expiration)
        trade = running.get(key)
        if trade is None and deal.realized:
            # It closed something bought or sold before this record began. IBKR knows the result.
            end = Trade(deal.symbol, deal.expiration, deal.at, shape({k: -q for k, q in deal.legs.items()}),
                        cash=deal.realized + deal.fees, fees=deal.fees, contracts=deal.contracts,
                        closed_at=deal.at, reason="Closed", deals=[deal.id])
            deal.action, deal.result = "close", end.result
            closed.append(end)
            continue
        if trade is None:
            trade = running[key] = Trade(deal.symbol, deal.expiration, deal.at, multiplier=deal.multiplier)
        before = dict(trade.held)
        for leg, count in deal.legs.items():
            trade.held[leg] = trade.held.get(leg, 0) + count
        trade.held = {leg: count for leg, count in trade.held.items() if count}
        trade.cash += deal.cash
        trade.fees += deal.fees
        trade.deals.append(deal.id)
        smaller = all(before.get(leg, 0) * count < 0 and abs(count) <= abs(before[leg])
                      for leg, count in deal.legs.items())
        deal.action = "open" if not before else "close" if smaller else "adjust"
        if trade.held and not smaller:
            _, loss = extremes(trade.held, trade.cash, trade.multiplier)
            trade.risk = max(trade.risk, loss)
            trade.strategy = shape(trade.held)
            trade.contracts = max(trade.contracts, int(gcd(*(int(abs(q)) for q in trade.held.values()))))
        if not trade.held:
            running.pop(key)
            trade.closed_at, trade.reason = deal.at, "Closed"
            deal.result = trade.result
            closed.append(trade)
    settle(today)
    return closed, list(running.values())


def summary(trades: list[Trade]) -> dict[str, Any] | None:
    """Results after fees. Trades with an unknown end are left out."""
    known = [t for t in trades if t.known]
    if not known:
        return None
    wins, losses = [t.result for t in known if t.result > 0], [t.result for t in known if t.result <= 0]
    days = [(t.closed_at - t.opened_at).days for t in known if t.closed_at]
    return {"trades": len(known),
            "pnl": round(sum(wins) + sum(losses), 2),
            "fees": round(sum(t.fees for t in known), 2),
            "win_rate": round(100 * len(wins) / len(known), 1),
            "average": round((sum(wins) + sum(losses)) / len(known), 2),
            "average_win": round(sum(wins) / len(wins), 2) if wins else 0.0,
            "average_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
            "profit_factor": round(sum(wins) / -sum(losses), 2) if sum(losses) < 0 else None,
            "average_days": round(sum(days) / len(days), 1)}


def everything(db: Session) -> list[Deal]:
    return join(_from_fills(list(db.scalars(select(ExecutionRow)))),
                [_from_ticket(o) for o in db.scalars(select(OrderTicket))],
                [_from_journal(j) for j in db.scalars(select(JournalRow))])


def deal_json(deal: Deal, note: str) -> dict[str, Any]:
    count = deal.contracts
    # A closing order is named after the trade that it closes.
    closes = deal.action == "close" or (not deal.action and deal.extra.get("closing"))
    name = shape({leg: -q for leg, q in deal.legs.items()} if closes else deal.legs)
    legs = sorted(deal.legs.items(), key=lambda leg: (leg[0][1], leg[0][0]))
    return {"id": deal.id, "at": deal.at, "source": deal.source, "status": deal.status,
            "confirmed": deal.confirmed, "action": deal.action, "symbol": deal.symbol,
            "expiration": deal.expiration, "contracts": count,
            "strategy": name,
            "legs": [{"right": right, "strike": strike, "quantity": q // count,
                      "price": deal.prices.get((right, strike))} for (right, strike), q in legs],
            "price": round(deal.cash / count / deal.multiplier, 4), "cash": round(deal.cash, 2),
            "fees": round(deal.fees, 2), "result": None if deal.result is None else round(deal.result, 2),
            "context": deal.extra.get("context"), "message": deal.extra.get("message"),
            "cancel": deal.extra.get("cancel", False), "entry": deal.extra.get("entry"), "note": note}


def trade_json(trade: Trade) -> dict[str, Any]:
    risk = trade.risk if 0 < trade.risk < inf else None
    result = round(trade.result, 2) if trade.known else None
    on_risk = round(100 * result / risk, 1) if risk and result is not None else None
    return {"symbol": trade.symbol, "expiration": trade.expiration, "strategy": trade.strategy,
            "contracts": trade.contracts, "opened_at": trade.opened_at, "closed_at": trade.closed_at,
            "reason": trade.reason, "fees": round(trade.fees, 2), "result": result,
            "risk": risk and round(risk, 2),
            "return_pct": on_risk}


class AlreadyWritten(ValueError):
    pass


def write(db: Session, key: str, source: str, data: dict[str, Any], now: datetime, again: bool) -> None:
    """Adds an entry, or replaces the one with this id. The same trade twice needs a confirmation."""
    row = db.get(JournalRow, key)
    if row is None and not again:
        facts = ("symbol", "expiration", "contracts", "price", "traded_on")
        legs = {(leg["right"], leg["strike"], leg["side"]) for leg in data["legs"]}
        for other in db.scalars(select(JournalRow)):
            if all(other.data[f] == data[f] for f in facts) and legs == {
                    (leg["right"], leg["strike"], leg["side"]) for leg in other.data["legs"]}:
                raise AlreadyWritten("This trade is already in the table")
    if row is None:
        db.add(row := JournalRow(id=key, created_at=now))
    else:
        data["context"] = row.data.get("context")  # what was known when it was first written
    row.source, row.data = source, data
    db.commit()


def note(db: Session, key: str, text: str, now: datetime) -> None:
    row = db.get(NoteRow, key)
    if not text.strip():
        if row:
            db.delete(row)
    else:
        if row is None:
            db.add(row := NoteRow(key=key))
        row.text, row.updated_at = text.strip(), now
    db.commit()
