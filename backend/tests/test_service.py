import threading
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import service
from nalpha.api import auth
from nalpha.api.main import app
from nalpha.broker.ibkr import AccountRefused, IbkrPaperBroker, check_account
from nalpha.broker.simulator import SimulatorBroker
from nalpha.db import (
    AgentReport,
    Base,
    Cycle,
    EquitySnapshot,
    IvHistory,
    OptionPrices,
    OrderRow,
    PositionRow,
    User,
)
from tests.conftest import wave


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def market(config, make_market, monkeypatch):
    monkeypatch.setattr(service, "strategy", lambda: config)
    return make_market({s: wave(size=0.02 + i / 5000) for i, s in enumerate(config["universe"])}, iv_now=0.31)


def test_cycle_is_saved_and_reloaded_exactly(db, config, market):
    cycle = service.run_cycle(db, "manual", market, SimulatorBroker(config))
    assert cycle.status == "done" and cycle.summary["opened"] >= 1
    assert len(cycle.summary["method"]) == 7
    portfolio = service.load_portfolio(db)
    snapshot = db.get(EquitySnapshot, date(2026, 6, 12))
    assert portfolio.equity == pytest.approx(snapshot.equity, abs=1)
    assert len(portfolio.positions) == cycle.summary["opened"] == db.query(OrderRow).count()
    assert db.query(AgentReport).count() > 20
    for p in portfolio.positions:
        assert sum(leg.quantity for leg in p.legs) == 0


def test_rerun_same_day_keeps_daily_limit(db, config, market):
    for _ in range(3):
        service.run_cycle(db, "manual", market, SimulatorBroker(config))
    assert db.query(PositionRow).count() <= config["risk"]["max_new_positions_per_day"]
    assert db.query(EquitySnapshot).count() == 1


def test_only_one_cycle_at_a_time(db):
    service.begin(db, "manual", "simulator")
    with pytest.raises(service.CycleBusy):
        service.begin(db, "manual", "simulator")


def test_failed_cycle_releases_the_lock_and_changes_nothing(db, config, market):
    class Broken(SimulatorBroker):
        def execute(self, *args):
            raise ConnectionError("secret detail")
    with pytest.raises(ConnectionError):
        service.run_cycle(db, "manual", market, Broken(config))
    failed = db.scalar(select(Cycle).execution_options(populate_existing=True))
    assert (failed.status, failed.error) == ("failed", "ConnectionError")
    assert db.query(PositionRow).count() == 0
    service.begin(db, "manual", "simulator")


def test_broker_iv_is_not_overwritten(db):
    day = date(2026, 6, 12)
    assert service.store_iv(db, {"SPY": {day: 0.2}}, "ibkr") == 1
    assert service.store_iv(db, {"SPY": {day: 0.9}}, "chain") == 0
    assert db.get(IvHistory, ("SPY", day)).iv == 0.2


def test_real_option_prices_are_kept_once_a_day(db, config, market):
    for _ in range(2):
        service.run_cycle(db, "manual", market, SimulatorBroker(config))
    rows = db.query(OptionPrices).all()
    assert rows and len(rows) == len({r.expiration for r in rows}) <= len(service.RECORDED_DAYS)
    for row in rows:
        assert row.symbol == "SPY" and row.day == market.today < row.expiration
        for right, strike, bid, ask, iv in row.quotes:
            assert right in "CP" and 0 < bid <= ask and iv > 0 and 0.85 <= strike / row.spot <= 1.05


def test_closed_market_saves_no_option_prices(db, market):
    market.is_open = False
    assert service.store_option_prices(db, "SPY", market) == 0
    assert db.query(OptionPrices).count() == 0


def test_failing_to_save_prices_does_not_fail_the_cycle(db, config, market, monkeypatch):
    def broken(*args):
        raise ConnectionError
    monkeypatch.setattr(service, "store_option_prices", broken)
    assert service.run_cycle(db, "manual", market, SimulatorBroker(config)).status == "done"


# IBKR locks

@pytest.mark.parametrize("port,managed,expected", [
    (7496, ["DU1"], "DU1"), (4001, ["DU1"], "DU1"), (7497, ["DU1"], ""), (7497, ["U1"], "U1"),
    (7497, ["DU2"], "DU1"), (7497, ["DU1", "DU2"], "DU1"), (7497, [], "DU1")])
def test_ibkr_refuses_wrong_accounts(port, managed, expected):
    with pytest.raises(AccountRefused):
        check_account(port, managed, expected)


def test_ibkr_broker_disconnects_when_refused(config, monkeypatch):
    class FakeIB:
        closed = False

        def managedAccounts(self):
            return ["DU_OTHER"]

        def disconnect(self):
            self.closed = True
    monkeypatch.setenv("IB_PORT", "7497")
    monkeypatch.setenv("IB_ACCOUNT", "DU_MINE")
    fake = FakeIB()
    with pytest.raises(AccountRefused):
        IbkrPaperBroker(config, fake)
    assert fake.closed


# API

@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    auth._failures.clear()
    app.dependency_overrides[auth.get_db] = lambda: db
    db.add(User(username="owner", password_hash=auth.hash_password("correct horse")))
    db.commit()
    yield TestClient(app)
    app.dependency_overrides.clear()


def log_in(client):
    token = client.post("/auth/login", json={"username": "Owner", "password": "correct horse"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_every_route_needs_login(client):
    for url in ("/dashboard", "/positions", "/orders", "/cycles", "/cycles/1", "/scanner", "/backtests", "/bots",
                "/trial", "/strategy", "/screener", "/options/SPY", "/options/SPY/2027-01-29",
                "/chart/SPY", "/ibkr", "/ibkr/orders", "/ibkr/SPY/2027-01-29/P500"):
        assert client.get(url).status_code == 401
        assert client.get(url, headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.post("/halt", json={"halted": True}).status_code == 401
    assert client.post("/cycles").status_code == 401


def test_login_is_throttled(client):
    codes = [client.post("/auth/login", json={"username": "owner", "password": "x"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_pages_work_empty_and_after_a_cycle(client, db, config, market):
    headers = log_in(client)
    pages = ("/dashboard", "/positions", "/orders", "/cycles", "/scanner", "/backtests", "/bots", "/trial",
             "/strategy")
    assert all(client.get(p, headers=headers).status_code == 200 for p in pages)
    cycle = service.run_cycle(db, "manual", market, SimulatorBroker(config))
    assert all(client.get(p, headers=headers).status_code == 200 for p in pages)
    assert client.get(f"/cycles/{cycle.id}", headers=headers).json()["reports"]
    assert client.get("/dashboard", headers=headers).json()["open_positions"] == cycle.summary["opened"]
    assert len(client.get("/scanner", headers=headers).json()["symbols"]) == len(config["universe"])


def test_halt_stops_entries(client, db, config, market):
    assert client.post("/halt", json={"halted": True}, headers=log_in(client)).json() == {"halted": True}
    assert service.run_cycle(db, "manual", market, SimulatorBroker(config)).summary["opened"] == 0


def test_forged_addresses_do_not_bypass_the_throttle(db, client, monkeypatch):
    monkeypatch.setattr(auth, "MAX_FAILURES_ANY_ADDRESS", 7)
    codes = [TestClient(app, client=(f"10.0.0.{i}", 1)).post(
        "/auth/login", json={"username": "owner", "password": "x"}).status_code for i in range(8)]
    assert codes == [401] * 7 + [429]


def test_there_is_only_ever_one_login(db, monkeypatch):
    from argparse import Namespace
    from contextlib import nullcontext

    from nalpha import cli
    monkeypatch.setattr(cli, "session", lambda: nullcontext(db))
    monkeypatch.setattr(cli, "read_password", lambda _: "nine-char")
    cli.set_login(Namespace(email="First@example.com"))
    cli.set_login(Namespace(email="Second@example.com"))
    assert [u.username for u in db.query(User)] == ["second@example.com"]


def test_password_prompt_shows_stars_and_handles_backspace(monkeypatch, capsys):
    import sys
    from types import SimpleNamespace

    from nalpha import cli
    keys = iter("ab\bc\xe0Hd\r")
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(getwch=lambda: next(keys)))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    assert cli.read_password("Password: ") == "acd"
    assert "acd" not in capsys.readouterr().out


def test_schedule_follows_new_york_hours_in_both_seasons():
    from datetime import UTC, datetime

    from nalpha.cli import trading_hours
    assert trading_hours(datetime(2026, 7, 1, 13, 37, tzinfo=UTC))       # 09:37 in summer
    assert not trading_hours(datetime(2026, 12, 23, 13, 37, tzinfo=UTC))  # 08:37 in winter
    assert trading_hours(datetime(2026, 12, 23, 20, 37, tzinfo=UTC))     # 15:37 in winter
    assert not trading_hours(datetime(2026, 7, 1, 20, 7, tzinfo=UTC))    # 16:07 in summer
    assert not trading_hours(datetime(2026, 12, 26, 16, 0, tzinfo=UTC))  # Saturday


def test_scheduled_runs_keep_half_an_hour_apart_but_retry_after_a_failure(db):
    from nalpha.cli import ran_recently
    now = datetime(2026, 12, 28, 15, 33, tzinfo=UTC)
    assert not ran_recently(db, now)
    db.add(Cycle(day=now.date(), status="failed", trigger="schedule", broker="simulator",
                 started_at=now - timedelta(minutes=10), summary={}))
    db.commit()
    assert not ran_recently(db, now)
    db.add(Cycle(day=now.date(), status="done", trigger="schedule", broker="simulator",
                 started_at=now - timedelta(minutes=20), summary={}))
    db.commit()
    assert ran_recently(db, now)
    assert not ran_recently(db, now + timedelta(minutes=10))


def test_the_web_server_clock_runs_only_when_needed(db, monkeypatch):
    from contextlib import nullcontext

    from nalpha.api import clock
    visits, runs, release = [], [], threading.Event()
    monkeypatch.setattr(clock.urllib.request, "urlopen",
                        lambda url, timeout: visits.append(url) or nullcontext(type("Reply", (), {"read": bytes})))
    monkeypatch.setattr(clock, "run_all", lambda commands: runs.append(commands) or release.wait(5))
    monkeypatch.setattr(clock, "session", lambda: nullcontext(db))
    assert not clock.tick("https://x", datetime(2026, 12, 26, 16, 0, tzinfo=UTC))  # Saturday: may sleep
    assert not visits
    assert not clock.tick("https://x", datetime(2026, 12, 28, 13, 30, tzinfo=UTC))  # 8:30: awake, not trading
    assert visits == ["https://x/health"] and not runs
    now = datetime(2026, 12, 28, 15, 0, tzinfo=UTC)
    assert clock.tick("https://x", now) and len(runs) == 1
    assert not clock.tick("https://x", now + timedelta(minutes=10))  # still running: visit only
    assert len(visits) == 3 and runs == [[["cycle", "--trigger", "schedule"]]]
    release.set()
    db.add(Cycle(day=now.date(), status="done", trigger="schedule", broker="simulator",
                 started_at=now, summary={}))
    db.commit()
    assert not clock.tick("https://x", now + timedelta(minutes=20)) and len(runs) == 1
    monkeypatch.setattr(clock, "waiting", lambda db, now: True)
    for thread in threading.enumerate():
        if thread.name == clock.RUN:
            thread.join(5)
    assert clock.tick("https://x", now + timedelta(minutes=20)) and runs[-1] == [["trial"]]
