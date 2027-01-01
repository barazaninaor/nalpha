import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import watchlists
from nalpha.api import auth, main
from nalpha.db import Base, ScreenerRow, WatchItem

LISTS = "/owner/watchlists"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as opened:
        opened.add(ScreenerRow(symbol="SPY", source="yahoo", daily={}, quote={},
                               row={"iv_rank": 55, "last": 740.2, "rsi": None}))
        opened.commit()
        yield opened


@pytest.fixture
def site(db):
    main.app.dependency_overrides |= {auth.get_db: lambda: db, auth.current_user: lambda: None}
    with TestClient(main.app) as opened:
        yield opened
    main.app.dependency_overrides.clear()


def items(answer, key):
    return {i["symbol"]: i for i in next(w["items"] for w in answer.json() if w["id"] == key)}


def test_the_first_lists_are_made_once(site):
    assert [w["name"] for w in site.get(LISTS).json()] == list(watchlists.FIRST.values())
    assert site.post(f"{LISTS}/avoid-now/delete").status_code == 200
    assert "Avoid Now" not in [w["name"] for w in site.get(LISTS).json()]
    assert site.post(f"{LISTS}/stars/delete").status_code == 409


def test_stars_move_without_a_loss_and_only_once(site):
    path = f"{LISTS}/stars/symbols/SPY"
    site.post(path, json={"note": "keep me"})
    for _ in range(2):
        found = items(site.post(f"{LISTS}/stars/import", json={"symbols": ["SPY", "KO", "KO", "GONE"]}), "stars")
        assert set(found) == {"SPY", "KO", "GONE"} and found["SPY"]["note"] == "keep me"


@pytest.mark.parametrize(("metric", "side", "value", "met"), [
    ("iv_rank", "above", 55, True), ("iv_rank", "above", 56, False), ("price", "below", 740.2, True),
    ("price", "below", 700, False), ("rsi", "above", 50, None)])
def test_a_trigger_is_compared_with_the_screener(site, metric, side, value, met):
    trigger = {"metric": metric, "side": side, "value": value}
    path = f"{LISTS}/wait-iv-rank/symbols/SPY"
    assert items(site.post(path, json={"trigger": trigger}), "wait-iv-rank")["SPY"]["met"] is met
    unknown = site.post(f"{LISTS}/wait-iv-rank/symbols/NEW", json={"trigger": trigger})
    assert items(unknown, "wait-iv-rank")["NEW"]["met"] is None


def test_a_symbol_is_changed_and_removed(site, db):
    path = f"{LISTS}/sell-premium/symbols/SPY"
    first = items(site.post(path, json={"note": " why "}), "sell-premium")["SPY"]
    db.get(WatchItem, ("sell-premium", "SPY")).added_on = main.date(2026, 1, 2)
    db.commit()
    changed = items(site.post(path, json={"note": "new"}), "sell-premium")["SPY"]
    assert (first["note"], changed["note"], changed["added_on"]) == ("why", "new", "2026-01-02")
    assert items(site.post(path, json={}), "sell-premium")["SPY"]["note"] == "new"  # a quick add wipes nothing
    assert not items(site.post(f"{path}/delete"), "sell-premium")


def test_lists_are_made_renamed_and_deleted_with_their_symbols(site, db):
    assert site.post(f"{LISTS}/mine", json={"name": "Energy"}).json()[-1]["name"] == "Energy"
    assert site.post(f"{LISTS}/mine", json={"name": "Oil"}).json()[-1]["name"] == "Oil"
    assert site.post(f"{LISTS}/other", json={"name": "oil"}).status_code == 409
    site.post(f"{LISTS}/mine/symbols/SPY", json={})
    site.post(f"{LISTS}/mine/delete")
    assert db.get(WatchItem, ("mine", "SPY")) is None
    assert site.post(f"{LISTS}/mine/symbols/SPY", json={}).status_code == 409


def test_wrong_input_is_refused(site):
    assert site.post(f"{LISTS}/mine", json={"name": "  "}).status_code == 422
    assert site.post(f"{LISTS}/stars/symbols/spy;", json={}).status_code == 422
    assert site.post(f"{LISTS}/stars/symbols/SPY", json={"note": "x" * 301}).status_code == 422


def test_watchlists_need_a_login(db):
    main.app.dependency_overrides |= {auth.get_db: lambda: db}
    try:
        with TestClient(main.app) as site:
            assert site.get(LISTS).status_code in (401, 403)
            for path in ("/mine", "/mine/delete", "/stars/import", "/stars/symbols/SPY",
                         "/stars/symbols/SPY/delete"):
                assert site.post(LISTS + path, json={"name": "x", "symbols": []}).status_code in (401, 403)
    finally:
        main.app.dependency_overrides.clear()
