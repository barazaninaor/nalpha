"""Orders the owner approves on the Calculator page, sent to the paper account through TWS.

The site only writes a ticket. `nalpha.live` on the owner's computer checks it again and sends it once. Four rules:
only a paper port and the exact account in IB_ACCOUNT, only trades with a limited loss, only limit orders,
and a ticket that TWS did not take within a minute is dropped, so nothing is sent long after the owner's click.
The trading bot does not use this file.
"""
from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nalpha import feed
from nalpha.broker.ibkr import AccountRefused, check_account
from nalpha.config import screener_symbols
from nalpha.db import OrderTicket, session
from nalpha.domain import Leg
from nalpha.quant import payoff

log = logging.getLogger(__name__)
TAKE = timedelta(seconds=60)
LOST = timedelta(minutes=2)
MOST = 100  # contracts in one order
ACTIVE = ("waiting", "sending", "working")


class Refused(ValueError):
    pass


def max_loss(ticket: dict[str, Any]) -> float:
    """Dollars for one contract, before fees. Refuses a trade that could lose without limit."""
    day = date.fromisoformat(ticket["expiration"])
    legs = [Leg(leg["right"], leg["strike"], day, leg["side"]) for leg in ticket["legs"]]
    if len({(leg.right, leg.strike) for leg in legs}) != len(legs):
        raise Refused("Two legs are the same option")
    try:
        profit, loss = payoff.extremes(legs, ticket["limit"], max(leg.strike for leg in legs), 0.0)
    except ValueError as error:
        raise Refused("This trade has no limit on its loss") from error
    if loss <= 0 or profit <= 0:
        raise Refused("The limit price is not possible for these strikes")
    return loss * 100


def check(ticket: dict[str, Any], free: float, today: date) -> None:
    if ticket["symbol"] not in screener_symbols():
        raise Refused("This symbol is not in the Screener")
    if date.fromisoformat(ticket["expiration"]) < today:
        raise Refused("This expiration has passed")
    if not 1 <= ticket["contracts"] <= MOST:
        raise Refused(f"An order can have 1 to {MOST} contracts")
    if (total := max_loss(ticket) * ticket["contracts"]) > free:
        raise Refused(f"The maximum loss of ${total:,.0f} is more than the free cash of ${free:,.0f}")


# For the site

def submit(db: Session, key: str, ticket: dict[str, Any], now: datetime) -> OrderTicket:
    """The same key twice is the same order, so a repeated click or a repeated request cannot double it."""
    if found := db.get(OrderTicket, key):
        return found
    state = feed.account(db, now)
    if not state["connected"] or not state["orders"] or not state["account"]:
        raise Refused("TWS is not connected, so the order was not sent")
    if not state["account"]["paper"]:
        raise Refused("Orders are allowed only in a paper account")
    check(ticket, state["account"]["free"], now.date())
    order = OrderTicket(id=key, created_at=now, updated_at=now, status="waiting", cancel=False, filled=0,
                        data=ticket)
    db.add(order)
    try:
        db.commit()
    except IntegrityError:  # two clicks arrived together, and the other one was saved first
        db.rollback()
        return db.get_one(OrderTicket, key)
    return order


def cancel(db: Session, key: str, now: datetime) -> OrderTicket:
    order = db.get(OrderTicket, key)
    if order is None:
        raise Refused("No such order")
    if order.status == "waiting":
        order.status, order.message, order.updated_at = "cancelled", "Cancelled before it was sent", now
    elif order.status in ACTIVE:
        order.cancel = True
    db.commit()
    return order


# For the owner's computer

def build(ib: Any, account: str, key: str, ticket: dict[str, Any]) -> tuple[Any, Any]:
    """The contract and its limit order. TWS buys a combination, so receiving a credit is a negative price."""
    from ib_async import ComboLeg, Contract, LimitOrder, Option
    options = [Option(ticket["symbol"], ticket["expiration"].replace("-", ""), leg["strike"], leg["right"],
                      "SMART", currency="USD") for leg in ticket["legs"]]
    ib.qualifyContracts(*options)
    if not all(option.conId for option in options):
        raise Refused("IBKR does not know one of these options")
    contract, action, price = options[0], "BUY", -ticket["limit"]
    if len(options) > 1:
        contract = Contract(symbol=ticket["symbol"], secType="BAG", exchange="SMART", currency="USD", comboLegs=[
            ComboLeg(conId=option.conId, ratio=1, action="BUY" if leg["side"] > 0 else "SELL", exchange="SMART")
            for option, leg in zip(options, ticket["legs"], strict=True)])
    order = LimitOrder(action, ticket["contracts"], round(price, 2), account=account, tif="DAY", orderRef=key)
    return contract, order


def follow(order: OrderTicket, trade: Any, now: datetime) -> None:
    """Copies what TWS says about an order."""
    state = trade.orderStatus
    said = [entry.message for entry in trade.log if entry.errorCode and entry.errorCode != 202]
    status = {"Filled": "filled", "Cancelled": "cancelled", "ApiCancelled": "cancelled",
              "Inactive": "refused"}.get(state.status, "working")
    if status == "cancelled" and said and not order.cancel and not state.filled:
        status = "refused"
    price = -float(state.avgFillPrice) if state.filled else None
    fresh = (status, int(state.filled), price, said[-1][:300] if said else None)
    if fresh != (order.status, order.filled, order.price, order.message):
        order.status, order.filled, order.price, order.message = fresh
        order.updated_at = now


class Trader:
    """A second connection to TWS, opened only when there is an order. The first one stays read-only."""

    def __init__(self, host: str, port: int, client: int, ib: Any = None) -> None:
        self.host, self.port, self.client, self.ib = host, port, client, ib

    def connect(self) -> str:
        if self.ib is None:
            from ib_async import IB
            self.ib = IB()
        expected = os.getenv("IB_ACCOUNT", "").strip()
        if not self.ib.isConnected():
            check_account(self.port, [expected], expected)  # the port and the paper account, before connecting
            self.ib.connect(self.host, self.port, clientId=self.client, timeout=10)
        try:
            return check_account(self.port, self.ib.managedAccounts(), expected)
        except AccountRefused:
            self.ib.disconnect()
            raise

    def close(self) -> None:
        if self.ib is not None:
            self.ib.disconnect()

    def work(self) -> int:
        with session() as db:
            active = db.scalars(select(OrderTicket).where(OrderTicket.status.in_(ACTIVE))
                                .order_by(OrderTicket.created_at)).all()
            if not active:
                return 0
            try:
                account = self.connect()
            except AccountRefused as error:
                for order in active:
                    if order.status == "waiting":
                        order.status, order.message = "refused", str(error)
                db.commit()
                return 0
            for order in active:
                self._one(db, order, account)
            return len(active)

    def _one(self, db: Session, order: OrderTicket, account: str) -> None:
        now = datetime.now(UTC)
        trade = next((t for t in self.ib.trades() if t.order.orderRef == order.id), None)
        if trade is not None:
            if order.cancel and not trade.isDone():
                self.ib.cancelOrder(trade.order)
                self.ib.sleep(1)
            follow(order, trade, now)
        elif order.status != "waiting":
            if now - feed.utc(order.updated_at) > LOST:
                order.status, order.message = "unknown", "TWS does not show this order any more. Check it in TWS"
        elif now - feed.utc(order.created_at) > TAKE:
            order.status, order.message = "expired", "TWS did not take it within a minute, so nothing was sent"
        else:
            try:
                check(order.data, float("inf"), now.date())
                contract, ready = build(self.ib, account, order.id, order.data)
                # Written down before sending. After a crash here the order is looked up, never sent again.
                order.status, order.updated_at = "sending", now
                db.commit()
                trade = self.ib.placeOrder(contract, ready)
                log.info("Order sent: %s, %d contracts", order.data["symbol"], order.data["contracts"])
                self.ib.sleep(2)
                follow(order, trade, datetime.now(UTC))
            except Refused as error:
                order.status, order.message = "refused", str(error)
        db.commit()
