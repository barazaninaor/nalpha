from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as Fake
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import feed, orders
from nalpha.api import auth
from nalpha.api.main import app
from nalpha.db import Base, OrderTicket

NOW = datetime.now(UTC)
DAY = (NOW + timedelta(days=30)).date().isoformat()
LEGS = [{"right": "P", "side": 1, "strike": 490.0}, {"right": "P", "side": -1, "strike": 500.0}]
SPREAD = {"symbol": "SPY", "strategy": "bull_put", "expiration": DAY, "legs": LEGS, "contracts": 2, "limit": 2.5}


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    monkeypatch.setenv("IB_ACCOUNT", "DTEST1")
    with Session(engine, expire_on_commit=False) as found:
        monkeypatch.setattr(orders, "session", lambda: nullcontext(found))
        connect(found)
        yield found


def connect(db, allowed=True, paper=True, free=5000):
    feed.put(db, feed.ALIVE, {"orders": allowed}, NOW)
    feed.put(db, feed.ACCOUNT, {"free": free, "paper": paper}, NOW)
    db.commit()


class Tws:
    def __init__(self, accounts=("DTEST1",)):
        self.accounts, self.sent, self.on, self.crash = accounts, [], False, False

    def isConnected(self):
        return self.on

    def connect(self, *_, **__):
        self.on = True

    def disconnect(self):
        self.on = False

    def managedAccounts(self):
        return list(self.accounts)

    def qualifyContracts(self, *options):
        for option in options:
            option.conId = 0 if option.strike == 999 else int(option.strike)

    def trades(self):
        return self.sent

    def placeOrder(self, contract, order):
        trade = Fake(contract=contract, order=order, log=[], isDone=lambda: False,
                     orderStatus=Fake(status="Submitted", filled=0, avgFillPrice=0))
        self.sent.append(trade)
        if self.crash:
            raise ConnectionError
        return trade

    def cancelOrder(self, order):
        next(t for t in self.sent if t.order is order).orderStatus.status = "Cancelled"

    def sleep(self, _):
        pass


def trader(tws, port=7497):
    return orders.Trader("127.0.0.1", port, 919, tws)


def test_an_approved_order_is_sent_once_and_followed(db):
    tws = Tws()
    assert trader(tws).work() == 0 and not tws.on  # without orders there is no second connection
    for _ in range(2):  # a double click
        orders.submit(db, "a", SPREAD, NOW)
    for _ in range(3):
        trader(tws).work()
    assert len(tws.sent) == 1 and db.get(OrderTicket, "a").status == "working"
    sent = tws.sent[0]
    assert (sent.order.action, sent.order.lmtPrice, sent.order.totalQuantity) == ("BUY", -2.5, 2)
    assert (sent.order.account, sent.order.tif, sent.order.orderType) == ("DTEST1", "DAY", "LMT")
    assert [(leg.conId, leg.action) for leg in sent.contract.comboLegs] == [(490, "BUY"), (500, "SELL")]
    sent.orderStatus = Fake(status="Filled", filled=2, avgFillPrice=-2.55)
    trader(tws).work()
    done = db.get(OrderTicket, "a")
    assert (done.status, done.filled, done.price) == ("filled", 2, 2.55)


def test_one_bought_option_is_a_plain_order(db):
    tws = Tws()
    orders.submit(db, "a", SPREAD | {"legs": [{"right": "C", "side": 1, "strike": 500.0}], "limit": -4.2}, NOW)
    trader(tws).work()
    assert tws.sent[0].contract.secType == "OPT" and float(tws.sent[0].order.lmtPrice) == 4.2


def test_unsafe_orders_never_leave(db):
    naked = [{"right": "C", "side": -1, "strike": 500.0}]
    for change in ({"legs": naked}, {"limit": 11.0}, {"limit": -1.0}, {"contracts": 50}, {"contracts": 0},
                   {"symbol": "NOPE"}, {"expiration": "2020-01-17"}, {"legs": [LEGS[0], LEGS[0] | {"side": -1}]}):
        with pytest.raises(orders.Refused):
            orders.submit(db, "a", SPREAD | change, NOW)
    for state in ({"allowed": False}, {"paper": False}, {"free": 100}):
        connect(db, **state)
        with pytest.raises(orders.Refused):
            orders.submit(db, "a", SPREAD, NOW)
    connect(db)
    with pytest.raises(orders.Refused):
        orders.submit(db, "a", SPREAD, NOW + timedelta(minutes=5))  # TWS was closed meanwhile
    assert db.get(OrderTicket, "a") is None


@pytest.mark.parametrize(("accounts", "port", "allowed"), [
    (("DOTHER",), 7497, "DTEST1"), (("DTEST1", "DTEST2"), 7497, "DTEST1"), (("DTEST1",), 7496, "DTEST1"),
    (("U123",), 7497, "U123"), (("DTEST1",), 7497, "")])
def test_only_the_named_paper_account_gets_orders(db, monkeypatch, accounts, port, allowed):
    orders.submit(db, "a", SPREAD, NOW)
    monkeypatch.setenv("IB_ACCOUNT", allowed)
    tws = Tws(accounts)
    trader(tws, port).work()
    assert not tws.sent and not tws.on and db.get(OrderTicket, "a").status == "refused"


def test_an_old_ticket_is_not_sent(db):
    orders.submit(db, "a", SPREAD, NOW).created_at = NOW - timedelta(minutes=2)
    tws = Tws()
    trader(tws).work()
    assert not tws.sent and db.get(OrderTicket, "a").status == "expired"


def test_a_crash_while_sending_does_not_send_twice(db):
    orders.submit(db, "a", SPREAD, NOW)
    tws = Tws()
    tws.crash = True
    with pytest.raises(ConnectionError):
        trader(tws).work()
    tws.crash = False
    trader(tws).work()
    assert len(tws.sent) == 1 and db.get(OrderTicket, "a").status == "working"
    tws.sent.clear()
    db.get(OrderTicket, "a").updated_at = NOW - timedelta(minutes=5)
    trader(tws).work()
    assert not tws.sent and db.get(OrderTicket, "a").status == "unknown"


def test_cancelling_and_refusals(db):
    tws = Tws()
    orders.submit(db, "a", SPREAD, NOW)
    assert orders.cancel(db, "a", NOW).status == "cancelled"
    orders.submit(db, "b", SPREAD, NOW)
    trader(tws).work()
    orders.cancel(db, "b", NOW)
    trader(tws).work()
    assert db.get(OrderTicket, "b").status == "cancelled" and len(tws.sent) == 1
    orders.submit(db, "c", SPREAD, NOW)
    trader(tws).work()
    tws.sent[1].orderStatus.status = "Cancelled"
    tws.sent[1].log.append(Fake(errorCode=201, message="Order rejected: margin"))
    trader(tws).work()
    refused = db.get(OrderTicket, "c")
    assert (refused.status, refused.message) == ("refused", "Order rejected: margin")


def test_two_clicks_at_the_same_moment_are_one_order(db, monkeypatch):
    first = orders.submit(db, "same", SPREAD, NOW)
    db.expunge(first)
    real, looks = db.get, []

    def not_yet(model, key, **options):  # the first look happens before the other request was saved
        looks.append(key)
        return None if model is OrderTicket and looks.count("same") == 1 else real(model, key, **options)
    monkeypatch.setattr(db, "get", not_yet)
    assert orders.submit(db, "same", SPREAD, NOW).id == "same"
    assert db.query(OrderTicket).count() == 1


def test_the_site_sends_refuses_and_cancels(db):
    app.dependency_overrides |= {auth.get_db: lambda: db, auth.current_user: lambda: None}
    try:
        with TestClient(app) as site:
            key = str(uuid4())
            for _ in range(2):  # a repeated click is the same order
                assert site.post(f"/ibkr/orders/{key}", json=SPREAD).json()["status"] == "waiting"
            assert [o["id"] for o in site.get("/ibkr/orders").json()] == [key]
            assert site.post(f"/ibkr/orders/{key}/cancel").json()["status"] == "cancelled"
            refused = site.post(f"/ibkr/orders/{uuid4()}", json=SPREAD | {"contracts": 50})
            assert refused.status_code == 409 and "free cash" in refused.json()["detail"]
            assert site.post(f"/ibkr/orders/{uuid4()}/cancel").status_code == 409
    finally:
        app.dependency_overrides.clear()


HELD = {("P", 490.0): 2, ("P", 500.0): -2}
CLOSE = SPREAD | {"closing": True, "limit": -1.2, "tif": "GTC", "legs": [
    {"right": "P", "side": -1, "strike": 490.0}, {"right": "P", "side": 1, "strike": 500.0}]}


def hold(db, tws, held):
    day = DAY.replace("-", "")
    feed.put(db, feed.POSITIONS, {"items": [
        {"symbol": "SPY", "expiration": DAY, "right": r, "strike": k, "quantity": q}
        for (r, k), q in held.items()]}, NOW)
    db.commit()
    tws.positions = lambda account: [
        Fake(position=q, contract=Fake(secType="OPT", symbol="SPY", right=r, strike=k, multiplier="100",
                                       lastTradeDateOrContractMonth=day)) for (r, k), q in held.items()]


def test_a_position_is_closed_and_the_account_is_read_again(db):
    tws = Tws()
    hold(db, tws, HELD)
    connect(db, free=0)  # closing needs no free cash
    orders.submit(db, "a", CLOSE, NOW)
    assert trader(tws).work() == 0
    order = tws.sent[0].order
    assert (order.action, float(order.lmtPrice), order.tif, order.totalQuantity) == ("BUY", 1.2, "GTC", 2)
    assert [leg.action for leg in tws.sent[0].contract.comboLegs] == ["SELL", "BUY"]
    with pytest.raises(orders.Refused):  # the first order already closes them
        orders.submit(db, "b", CLOSE | {"contracts": 1}, NOW)
    tws.sent[0].orderStatus = Fake(status="Filled", filled=2, avgFillPrice=1.15)
    assert trader(tws).work() == 2 and db.get(OrderTicket, "a").price == -1.15


def test_one_held_option_is_sold(db):
    tws = Tws()
    hold(db, tws, {("C", 500.0): 1})
    sale = {"legs": [{"right": "C", "side": -1, "strike": 500.0}], "contracts": 1, "limit": 3}
    orders.submit(db, "a", CLOSE | sale, NOW)
    trader(tws).work()
    assert (tws.sent[0].order.action, tws.sent[0].order.lmtPrice) == ("SELL", 3)
    tws.sent[0].orderStatus = Fake(status="Filled", filled=1, avgFillPrice=3.1)
    trader(tws).work()
    assert db.get(OrderTicket, "a").price == 3.1


def test_closing_cannot_open_or_reverse_anything(db):
    tws = Tws()
    hold(db, tws, HELD)
    for change in ({"contracts": 3}, {"legs": LEGS}, {"legs": CLOSE["legs"][:1] * 2}, {"symbol": "QQQ"},
                   {"legs": [{"right": "C", "side": -1, "strike": 500.0}]}, {"limit": -10.5},
                   {"legs": CLOSE["legs"][:1], "limit": 1}):
        with pytest.raises(orders.Refused):
            orders.submit(db, "a", CLOSE | change, NOW)
    orders.submit(db, "a", CLOSE, NOW)
    tws.positions = lambda account: []  # closed in TWS a moment before
    trader(tws).work()
    assert not tws.sent and db.get(OrderTicket, "a").status == "refused"
