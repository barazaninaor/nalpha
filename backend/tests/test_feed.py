from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace as Fake

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import feed
from nalpha.db import Base, FeedRow

NOW = datetime(2026, 12, 28, 17, 0, tzinfo=UTC)
DAY = date(2027, 1, 29)


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as found:
        monkeypatch.setattr(feed, "session", lambda: nullcontext(found))
        monkeypatch.setenv("IB_READ_ACCOUNT", "DTEST1")
        yield found


def option(symbol, right, strike, position, cost, day="20270129"):
    return Fake(position=position, avgCost=cost, contract=Fake(
        secType="OPT", symbol=symbol, right=right, strike=strike, multiplier="100",
        lastTradeDateOrContractMonth=day))


def stock(symbol, position):
    return Fake(position=position, avgCost=50, contract=Fake(secType="STK", symbol=symbol))


class Tws:
    """An account kept in shekels, and late prices for every contract except the strike 999."""
    fills = ()

    def __init__(self, accounts=("DTEST1",)):
        self.accounts, self.held, self.open, self.types = accounts, [option("SPY", "P", 500, -1, 300)], 0, []

    def managedAccounts(self):
        return list(self.accounts)

    def accountValues(self, _):
        return [Fake(tag=t, value=v, currency=c) for t, v, c in (
            ("NetLiquidation", "36000", "ILS"), ("TotalCashValue", "18000", "ILS"),
            ("AvailableFunds", "7200", "ILS"),
            ("ExchangeRate", "3.6", "USD"), ("ExchangeRate", "1", "ILS"))]

    def portfolio(self, _):
        return [Fake(contract=Fake(**vars(p.contract), currency="USD"), position=p.position, marketPrice=2.5,
                     marketValue=250 * p.position, averageCost=p.avgCost, unrealizedPNL=50) for p in self.held]

    def reqExecutions(self):
        return self.fills

    def positions(self, _):
        return self.held

    def qualifyContracts(self, *contracts):
        for c in contracts:
            c.conId = 0 if c.strike == 999 else 1

    def reqMarketDataType(self, kind):
        self.types.append(kind)

    def reqMktData(self, contract, *_):
        self.open += 1
        greeks = Fake(delta=-0.3, gamma=0.01, theta=-0.05, vega=0.4, impliedVol=0.2, undPrice=500.0)
        return Fake(bid=1.0, ask=1.2, modelGreeks=greeks, marketDataType=3)

    def cancelMktData(self, _):
        self.open -= 1

    def sleep(self, _):
        pass


def test_the_site_asks_and_tws_answers(db):
    tws = Tws()
    assert feed.account(db, NOW) == {"connected": False, "orders": False, "account": None}
    assert feed.quotes(db, "SPY", DAY, "P500", NOW)["status"] == "offline"
    assert feed.serve(tws, datetime.now(UTC), True) == 0
    now = datetime.now(UTC)
    account = feed.account(db, now)
    assert account["connected"] and account["account"]["size"] == 10000 and account["account"]["free"] == 2000
    assert account["account"]["at_risk"] == 49700 and account["account"]["paper"]
    assert feed.quotes(db, "SPY", DAY, "P500,P999", now)["status"] == "waiting"
    assert feed.serve(tws, now, False) == 1 and feed.serve(tws, now, False) == 0
    answer = feed.quotes(db, "SPY", DAY, "P999,P500", datetime.now(UTC))
    assert answer["status"] == "ready" and answer["data"]["spot"] == 500 and not answer["data"]["live"]
    assert answer["data"]["legs"] == {"P500": {"bid": 1.0, "ask": 1.2, "iv": 0.2, "delta": -0.3, "gamma": 0.01,
                                               "theta": -0.05, "vega": 0.4}}
    assert tws.open == 0 and tws.types[-1] == 1  # nothing is left streaming in the owner's TWS
    later = datetime.now(UTC) + timedelta(seconds=70)
    assert feed.quotes(db, "SPY", DAY, "P500,P999", later)["status"] == "waiting"  # old answers are asked again
    assert feed.account(db, later + timedelta(minutes=5))["connected"] is False


def test_any_other_account_is_left_alone(db, monkeypatch):
    assert feed.read_account(Tws(("U1234567",))) is None
    assert feed.read_account(Tws(("DTEST1", "DTEST2"))) is None
    monkeypatch.setenv("IB_READ_ACCOUNT", "")
    assert feed.read_account(Tws(("",))) is None


def test_strange_questions_are_refused_and_old_ones_are_deleted(db):
    for symbol, legs in (("NOPE", "P500"), ("SPY", "X500"), ("SPY", "P1,P2,P3,P4,P5"), ("SPY", "P5|0")):
        with pytest.raises(ValueError):
            feed.quotes(db, symbol, DAY, legs, NOW)
    db.add(FeedRow(key="SPY|2027-01-29|P1", asked_at=NOW - timedelta(minutes=6), data={}))
    db.commit()
    assert feed.serve(Tws(), NOW, True) == 0


def test_the_risk_of_open_positions():
    spread = [option("SPY", "P", 500, -2, 300), option("SPY", "P", 490, 2, 200)]
    assert feed.risk(spread) == (1800, [])
    condor = [*spread, option("SPY", "C", 520, -2, 300), option("SPY", "C", 530, 2, 200)]
    assert feed.risk(condor) == (1600, [])
    assert feed.risk([option("F", "C", 12, 3, 40)]) == (120, [])
    assert feed.risk([option("F", "C", 12, -1, 40)]) == (0, ["F"])
    assert feed.risk([option("F", "C", 12, -1, 40), stock("F", 100)]) == (0, [])
    assert feed.risk([option("F", "C", 12, -2, 40), stock("F", 100)]) == (0, ["F"])
