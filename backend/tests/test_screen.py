from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import live, screen
from nalpha.config import screener_symbols, strategy
from nalpha.data.market import Events
from nalpha.db import Base, IvHistory, ScreenerRow
from nalpha.domain import Quote
from tests.conftest import make_bars, wave

NOON = datetime(2026, 12, 28, 17, 0, tzinfo=UTC)  # Monday, 12:00 in New York
INFO = {"group": "technology", "kind": "stock", "bot": False}


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as found:
        yield found


def options(spread: float, interest: int) -> list[Quote]:
    return [Quote(k, r, date(2027, 1, 29), 2.0 - spread / 2, 2.0 + spread / 2, 0.3, 0.5, interest)
            for k in (95, 100, 105) for r in "CP"]


def test_the_symbol_list_keeps_the_trading_universe_apart():
    symbols, universe = screener_symbols(), strategy()["universe"]
    assert len(symbols) == 489 and {s for s, i in symbols.items() if i["bot"]} == set(universe)
    assert all(isinstance(s, str) for s in symbols) and not symbols["SQQQ"]["bot"]


def test_liquidity_needs_both_a_tight_spread_and_open_contracts():
    assert screen.liquidity(options(0.04, 10_000), 100) == (5, 2.0)
    assert screen.liquidity(options(0.04, 200), 100)[0] == 2  # tight, but hardly anyone holds them
    assert screen.liquidity(options(1.0, 10_000), 100)[0] == 0
    assert screen.liquidity(options(0.04, 10_000)[:2], 100) is None


def test_a_row_uses_the_newest_price():
    closes = [100.0] * 252 + [110.0]
    daily = {"closes": closes, "last_day": "2026-12-24", "iv": 0.30, "iv_range": [0.20, 0.40]}
    quote = {"price": 121.0, "previous": 110.0, "low52": 100.0, "high52": 142.0, "day": "2026-12-28"}
    row = screen.build_row("X", INFO, daily, quote)
    assert (row["today_pct"], row["m12"], row["range52"], row["iv_rank"]) == (10.0, 21.0, 50, 50)
    assert row["month"][-2:] == [110.0, 121.0] and row["realized"] > 0
    same_day = screen.build_row("X", INFO, daily, quote | {"day": "2026-12-24"})
    assert same_day["month"][-2:] == [100.0, 121.0]
    assert screen.build_row("X", INFO, daily, quote | {"iv": 0.44})["iv_rank"] == 100  # a new high of the year


def test_a_symbol_without_history_has_empty_cells_not_guesses():
    row = screen.build_row("X", INFO, {}, {"price": float("nan")})
    assert all(row[k] is None for k in ("last", "today_pct", "iv_rank", "rsi", "m3", "range52", "liquidity"))


def test_yahoo_does_not_replace_a_fresh_ibkr_price(db):
    quote = {"name": "Agilent", "earnings": "2027-02-25"}
    db.add(ScreenerRow(symbol="A", source="yahoo", daily={}, quote=quote, row={}))
    db.commit()
    assert screen.save(db, {"A": {"price": 10.0, "previous": 9.0}}, "ibkr", NOON) == 1
    assert screen.save(db, {"A": {"price": 11.0}}, "yahoo", NOON + timedelta(minutes=10)) == 0
    row = db.get(ScreenerRow, "A").row
    assert (row["last"], row["name"], row["earnings"]) == (10.0, "Agilent", "2027-02-25")
    assert screen.save(db, {"A": {"price": 11.0}}, "yahoo", NOON + timedelta(minutes=25)) == 1


def test_prices_are_refreshed_only_in_market_hours_and_when_old(db):
    assert not screen.due(db, NOON)  # nothing measured yet
    before = NOON - timedelta(minutes=20)
    db.add(ScreenerRow(symbol="A", source="yahoo", daily={}, quote={}, row={}, priced_at=before))
    db.commit()
    assert screen.due(db, NOON) and not screen.due(db, NOON - timedelta(minutes=10))
    assert not screen.due(db, datetime(2027, 1, 2, 17, 0, tzinfo=UTC))  # Saturday


class Market:
    """Two symbols: one complete, one that Yahoo knows nothing about."""
    today, is_open = date(2026, 12, 28), True

    def __init__(self, *_):
        pass

    def bars(self, name):
        return None if name == "AA" else make_bars(wave(400, 0.001), end=date(2026, 12, 24))

    def iv(self, name):
        return None if name == "AA" else 0.35

    def spot(self, name):
        return 100.0

    def expirations(self, name):
        return [date(2027, 1, 29)]

    def quotes(self, name, day):
        return [] if name == "AA" else options(0.04, 10_000)

    def events(self, name):
        return Events(date(2027, 1, 21), date(2027, 1, 5))

    def forget(self, name):
        pass


def test_measuring_runs_once_a_day_and_keeps_old_values_when_data_is_missing(db, monkeypatch):
    monkeypatch.setattr(screen, "YahooMarket", Market)
    db.add(ScreenerRow(symbol="AA", source="yahoo", daily={"liquidity": 4}, quote={}, row={}))
    db.commit()
    assert screen.measure(db, NOON, ["A", "AA"]) == 2
    good, poor = db.get(ScreenerRow, "A"), db.get(ScreenerRow, "AA")
    assert good.daily["liquidity"] == 5 and sum(good.daily["techs"]) > 10
    assert good.daily["ex_dividend"] == "2027-01-05"
    assert poor.daily["liquidity"] == 4 and poor.measured_on is None
    assert db.get(IvHistory, ("A", date(2026, 12, 28))).iv == 0.35
    assert screen.measure(db, NOON + timedelta(minutes=30), ["A"]) == 0  # too early


def test_options_are_measured_again_during_the_day_but_candles_are_not(db, monkeypatch):
    monkeypatch.setattr(screen, "YahooMarket", Market)
    screen.measure(db, NOON, ["A"])
    monkeypatch.setattr(Market, "iv", lambda self, name: 0.50)
    monkeypatch.setattr(Market, "events", None)  # asking again would fail
    asked = []
    monkeypatch.setattr(Market, "__init__", lambda self, names, *_: asked.extend(names))
    before = dict(db.get(ScreenerRow, "A").daily)
    assert screen.measure(db, NOON + timedelta(hours=1), ["A"]) == 1
    after = db.get(ScreenerRow, "A").daily
    assert after["iv"] == 0.50 and after["closes"] == before["closes"] and asked == []
    assert after["ex_dividend"] == "2027-01-05"


class Tws:
    """Answers like TWS, and records every request, to prove that nothing else is asked."""
    def __init__(self, kind=1):
        self.kind, self.asked, self.cancelled, self.most = kind, [], 0, 0

    def reqMarketDataType(self, kind):
        assert kind == 1

    def reqMktData(self, contract, ticks, snapshot, regulatory):
        self.asked.append(contract)
        self.most = max(self.most, len(self.asked) - self.cancelled)
        price = float("nan") if contract == "AA" else 50.0
        return SimpleNamespace(last=price, marketPrice=lambda: price, close=49.0, impliedVolatility=0.25,
                               low52week=40.0, high52week=60.0, marketDataType=self.kind)

    def sleep(self, _):
        pass

    def cancelMktData(self, _):
        self.cancelled += 1


def test_live_ibkr_prices_are_read_in_small_groups():
    contracts = {s: s for s in list(screener_symbols())[:200]} | {"AA": "AA"}
    tws = Tws()
    assert live.has_live_prices(tws, "SPY") and tws.most == 1
    found = live.read_quotes(tws, contracts, date(2026, 12, 28))
    assert "AA" not in found and tws.cancelled == len(contracts) + 1 == len(tws.asked)
    assert tws.most <= 40  # leaves room for the owner's own windows in TWS
    assert found["SPY"]["iv"] == 0.25 and found["SPY"]["high52"] == 60.0


def test_late_ibkr_prices_are_never_requested_in_bulk():
    tws = Tws(kind=3)
    assert not live.has_live_prices(tws, "SPY") and tws.asked == ["SPY"] and tws.cancelled == 1


def test_the_page_names_the_source_of_most_prices(db):
    from nalpha.api.main import screener
    assert screener(db) == {"updated_at": None, "source": None, "rows": []}
    for symbol, source, minutes in (("A", "yahoo", 5), ("AA", "yahoo", 5), ("AAL", "ibkr", 0)):
        db.add(ScreenerRow(symbol=symbol, source=source, daily={}, quote={}, row={"symbol": symbol},
                           priced_at=NOON - timedelta(minutes=minutes)))
    db.commit()
    page = screener(db)
    assert page["source"] == "yahoo" and len(page["rows"]) == 3 and page["updated_at"].minute == 0


def test_missing_iv_history_is_loaded_and_gives_an_iv_rank(db, monkeypatch):
    days = {date(2026, 12, 24) - timedelta(days=i): 0.2 + 0.001 * (i % 100) for i in range(300)}
    monkeypatch.setattr(live, "session", lambda: nullcontext(db))
    monkeypatch.setattr(live, "missing_history", lambda today: ["A", "AA"])
    monkeypatch.setattr(live, "iv_history", lambda ib, contract: days if contract == "A" else {})
    db.add(ScreenerRow(symbol="A", source="yahoo", daily={}, quote={}, row={}))
    db.commit()
    tried = set()
    assert live.load_history(None, {"A": "A", "AA": "AA"}, date(2026, 12, 28), np.inf, tried) == 1
    assert db.get(ScreenerRow, "A").daily["iv_range"] == pytest.approx([0.2, 0.299]) and tried == {"A", "AA"}
    assert db.get(ScreenerRow, "A").row["iv_rank"] == 0  # shown at once, without waiting for a price
    assert live.load_history(None, {"A": "A", "AA": "AA"}, date(2026, 12, 28), np.inf, tried) == 0


def test_a_price_belongs_to_the_last_trading_day():
    assert live.session_day(NOON) == date(2026, 12, 28)
    assert live.session_day(datetime(2026, 12, 28, 13, 0, tzinfo=UTC)) == date(2026, 12, 25)  # Monday 8:00
    assert live.session_day(datetime(2027, 1, 3, 17, 0, tzinfo=UTC)) == date(2027, 1, 1)  # Sunday
