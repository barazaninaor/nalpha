from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from nalpha import bots, service, trial
from nalpha.db import Base, Cycle, PositionRow, TrialTrade
from nalpha.domain import Quote
from nalpha.quant import black_scholes as bs

MONDAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 19, 5, tzinfo=UTC)     # 14:05 in New York
EVENING = datetime(2026, 12, 28, 21, 35, tzinfo=UTC)  # 16:35


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session


def look(spot=6001.0, vix=15.0, average=5950.0, call=5.0, wing=2.0):
    """Mids: short legs cost `call` and `call`, wings cost `wing` each, so the credit is 2 * (call - wing)."""
    mids = {("P", 5995.0): call, ("P", 5990.0): wing, ("C", 6005.0): call, ("C", 6010.0): wing}
    quotes = {k: Quote(k[1], k[0], MONDAY, m - 0.1, m + 0.1, 0.0, 0.0) for k, m in mids.items()}
    return trial.Look(spot, vix, [average] * 60, quotes)


class Source:
    def __init__(self, seen=None, close=None):
        self.seen, self.last = seen, close

    def look(self, now):
        return self.seen

    def close(self, day):
        return self.last


def test_a_trade_is_opened_once_and_settled_at_the_close(db):
    credit = look(call=3.5)  # credit 3.00 at mid
    assert trial.run(db, NOW, Source(credit)) == "decided"
    row = db.get(TrialTrade, MONDAY)
    assert row.status == "open" and row.credit == pytest.approx(2.8)  # half of each 0.10 half-spread, 4 legs
    assert row.risk == pytest.approx(220 + 5.2)
    assert trial.run(db, NOW + timedelta(minutes=10), Source(credit)) == "nothing to do"
    assert trial.run(db, EVENING, Source()) == "no closing price yet" and row.status == "open"
    assert trial.run(db, EVENING, Source(close=6000.0)) == "settled"
    assert row.pnl == pytest.approx(274.8)
    result = trial.summary(db)
    assert (result["trades"], result["win_rate"], result["pnl"]) == (1, 100.0, 274.8)


@pytest.mark.parametrize("close,pnl", [(5900.0, -225.2), (6100.0, -225.2), (5992.0, -25.2)])
def test_the_loss_never_exceeds_the_stated_risk(close, pnl):
    row = trial.decide(MONDAY, look(call=3.5))
    trial.settle(row, close)
    assert row.pnl == pytest.approx(pnl) and row.pnl >= -row.risk


@pytest.mark.parametrize("change,reason", [
    ({"vix": 20.5}, "VIX"), ({"average": 6100.0}, "average"), ({"call": 3.0}, "credit")])
def test_a_day_that_breaks_a_rule_is_recorded_as_skipped(db, change, reason):
    trial.run(db, NOW, Source(look(**{"call": 3.5, **change})))
    row = db.get(TrialTrade, MONDAY)
    assert row.status == "skipped" and reason in row.reason and row.pnl is None
    assert trial.summary(db)["trades"] == 0


def test_missing_data_waits_and_the_window_is_respected(db):
    partial = look(call=3.5)
    del partial.quotes["C", 6010.0]
    for source in (Source(None), Source(partial)):
        assert trial.run(db, NOW, source) == "no complete quotes"
    assert db.get(TrialTrade, MONDAY) is None
    good = Source(look(call=3.5))
    for early_late in (NOW - timedelta(minutes=10), NOW + timedelta(minutes=30)):
        assert trial.run(db, early_late, good) == "nothing to do"
    assert trial.run(db, NOW + timedelta(days=2), good) == "nothing to do"  # Wednesday


def test_a_missing_strike_is_rebuilt_from_its_neighbours():
    t, spot = 2.25 / 24 / 365, 6003.0  # the true time differs from the one assumed inside
    price = lambda right, k: bs.price(right, spot, k, t, 0.12 - 0.0004 * (k - spot), 0.0)  # noqa: E731
    quotes = {(r, float(k)): Quote(k, r, MONDAY, price(r, k) - 0.05, price(r, k) + 0.05, 0.0, 0.0)
              for r in "CP" for k in range(5970, 6040, 10)}
    seen = trial.Look(spot, 15.0, [5950.0] * 60, quotes)
    for right, strike in (("P", 5995.0), ("C", 6015.0), ("P", 5985.0)):
        quote, estimated = trial.find(seen, right, strike)
        assert estimated and quote.mid == pytest.approx(price(right, strike), abs=0.03)
    assert trial.find(seen, "C", 6000.0)[1] is False and trial.find(seen, "C", 6100.0) == (None, False)
    legs = trial.decide(MONDAY, seen).legs
    assert not legs or sum(leg["estimated"] for leg in legs) == 2


def test_the_trial_never_touches_the_portfolio_and_obeys_the_halt(db):
    before = service.system_state(db).cash
    trial.run(db, NOW, Source(look(call=3.5)))
    assert service.system_state(db).cash == before and not db.query(PositionRow).count() + db.query(Cycle).count()
    assert "halted" in trial.decide(MONDAY, look(call=3.5), halted=True).reason


def test_the_index_price_comes_from_the_options():
    quotes = {(r, k): Quote(k, r, MONDAY, m, m, 0, 0) for k in (5995.0, 6000.0, 6005.0)
              for r, m in (("C", 10 + 6002 - k), ("P", 10.0))}
    assert trial.implied_spot(quotes, 6000) == pytest.approx(6002)
    assert trial.implied_spot(quotes, 6200) is None


def test_backtest_and_trial_share_the_rules():
    assert bots.sandwich_problem(MONDAY, 20, 101, 100, 2.5) is None
    assert bots.sandwich_problem(date(2026, 12, 30), 15, 101, 100, 3) == "No trades on Wednesday"
