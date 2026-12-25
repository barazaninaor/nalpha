"""The owner's transactions and portfolio."""
from datetime import UTC, date, datetime, timedelta
from math import inf
from types import SimpleNamespace as Fake
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nalpha import feed, journal, portfolio
from nalpha.api import auth, main
from nalpha.db import Base, ExecutionRow, FeedRow, OrderTicket, OwnerSnapshot, ScreenerRow

NOW = datetime(2026, 12, 28, 17, 0, tzinfo=UTC)
DAY = date(2027, 1, 29)
FACTS = {"last": 500.0, "iv": 20.0, "realized": 18.0, "beta": 1.0, "earnings": None}


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    monkeypatch.setenv("IB_READ_ACCOUNT", "DTEST1")
    with Session(engine, expire_on_commit=False) as found:
        found.add(ScreenerRow(symbol="SPY", row=FACTS, daily={}, quote={}, source="yahoo", measured_on=NOW.date()))
        found.commit()
        yield found


def fill(order, strike, side, count, price, at=NOW, ref="", fee=1.0, realized=0.0, account="DTEST1", kind="OPT",
         number="01", right="P"):
    return Fake(
        contract=Fake(secType=kind, symbol="SPY", right=right, strike=strike, multiplier="100", currency="USD",
                      lastTradeDateOrContractMonth="20270129"),
        execution=Fake(acctNumber=account, execId=f"{order}.{strike}.{side}.{number}", permId=order, orderRef=ref,
                       time=at, shares=count, side=side, price=price),
        commissionReport=Fake(commissionAndFees=fee, realizedPNL=realized))


def opened(order=1, ref="", count=2, at=NOW):
    return [fill(order, 500, "SLD", count, 3.0, at, ref), fill(order, 490, "BOT", count, 2.0, at, ref)]


def shut(order=2, count=2, at=NOW + timedelta(days=3)):
    return [fill(order, 500, "BOT", count, 1.0, at), fill(order, 490, "SLD", count, 0.6, at)]


def written(**changes):
    return {"source": "manual", "symbol": "SPY", "strategy": "bull_put", "expiration": "2027-01-29",
            "traded_on": "2026-12-28", "contracts": 2, "price": 1.0, "fees": 2.6,
            "legs": [{"right": "P", "side": -1, "strike": 500, "price": 3.0},
                     {"right": "P", "side": 1, "strike": 490, "price": 2.0}]} | changes


def none(*_):
    return None


def test_fills_are_copied_once_and_only_from_this_account(db):
    whole = fill(1, 0, "SLD", 2, 1.0, kind="BAG")
    other = fill(9, 500, "SLD", 2, 3.0, account="U999")
    assert feed.save_fills(db, [whole, other, *opened()]) == 2
    late = fill(1, 500, "SLD", 2, 3.0, fee=1.3, number="02")  # a correction of the same fill
    assert feed.save_fills(db, [late]) == 0
    db.commit()
    assert db.query(ExecutionRow).count() == 2
    deal, = journal.everything(db)
    assert (deal.cash, round(deal.fees, 2), deal.contracts, journal.shape(deal.legs)) == (200, 2.3, 2, "bull_put")


def test_missing_reports_do_not_break_fees(db):
    feed.save_fills(db, [fill(1, 500, "SLD", 1, 3.0, fee=0, realized=1.7e308)])
    feed.save_fills(db, [fill(1, 500, "SLD", 1, 3.0, fee=1.0)])
    feed.save_fills(db, [fill(1, 500, "SLD", 1, 3.0, fee=0)])
    row = db.query(ExecutionRow).one()
    assert (row.fee, row.realized) == (1.0, 0)


def test_a_round_trip_has_a_result_after_fees(db):
    feed.save_fills(db, opened() + shut())
    deals = journal.everything(db)
    closed, still = journal.ledger(deals, date(2027, 1, 5), none)
    assert not still and [d.action for d in deals] == ["open", "close"]
    trade = journal.trade_json(closed[0])
    assert trade["result"] == 200 - 80 - 4 and trade["risk"] == 1800 and trade["contracts"] == 2
    assert deals[1].result == trade["result"] and trade["strategy"] == "bull_put"
    facts = journal.summary(closed)
    assert facts["win_rate"] == 100 and facts["average_days"] == 3 and facts["profit_factor"] is None


def test_partial_close_and_expiration(db):
    feed.save_fills(db, opened() + shut(count=1))
    deals = journal.everything(db)
    _, still = journal.ledger(deals, date(2027, 1, 5), none)
    assert still[0].held == {("P", 500.0): -1, ("P", 490.0): 1}
    closed, still = journal.ledger(journal.everything(db), date(2027, 2, 1), lambda *_: 495.0)
    assert not still and closed[0].reason == "Expired" and closed[0].result == 200 - 40 - 500 - 4
    unknown, _ = journal.ledger(journal.everything(db), date(2027, 2, 1), none)
    assert journal.trade_json(unknown[0])["result"] is None and journal.summary(unknown) is None


def test_closing_something_older_than_the_record_uses_the_result_of_ibkr(db):
    feed.save_fills(db, [fill(5, 500, "BOT", 1, 1.0, realized=140.0)])
    deals = journal.everything(db)
    closed, still = journal.ledger(deals, date(2027, 1, 5), none)
    assert not still and closed[0].result == 140 and deals[0].action == "close"
    assert closed[0].strategy == "short_put"


def test_a_site_order_and_its_fills_are_one_deal(db):
    data = written(limit=0.95)
    db.add(OrderTicket(id="ticket", created_at=NOW, updated_at=NOW, status="working", cancel=False, filled=0,
                       data=data))
    db.commit()
    waiting, = journal.everything(db)
    assert waiting.status == "working" and journal.ledger([waiting], NOW.date(), none) == ([], [])
    feed.save_fills(db, opened(ref="ticket"))
    deal, = journal.everything(db)
    assert (deal.id, deal.status, deal.confirmed, deal.cash) == ("ticket", "filled", True, 200)


def test_a_written_trade_joins_its_fills_once(db):
    body = {k: v for k, v in written(price=0.9).items() if k != "source"}
    journal.write(db, "a", "screenshot", dict(body), NOW, False)
    with pytest.raises(journal.AlreadyWritten):
        journal.write(db, "b", "manual", dict(body), NOW, False)
    journal.write(db, "b", "manual", dict(body), NOW, True)  # it really happened twice
    assert sum(d.cash for d in journal.everything(db)) == 360
    feed.save_fills(db, opened())
    deals = journal.everything(db)
    assert sorted((d.id, d.cash, d.confirmed) for d in deals) == [("a", 200, True), ("b", 180, False)]


def test_shapes_and_limits():
    condor = {("P", 90): 1, ("P", 95): -1, ("C", 105): -1, ("C", 110): 1}
    assert journal.shape(condor) == "iron_condor" and journal.extremes(condor, 200) == (200, 300)
    assert journal.shape({("P", 95): 1, ("P", 100): -1, ("C", 100): -1, ("C", 105): 1}) == "iron_butterfly"
    assert journal.extremes({("C", 100): -1}, 100) == (100, inf)
    assert journal.extremes({("C", 100): 1}, -100) == (inf, 100)
    assert journal.shape({("", 0.0): 100}) == "shares"
    assert portfolio.crossings({("P", 500): -1, ("P", 490): 1}, 100) == [499.0]


def hold(db, *items, at=None):
    at = at or datetime.now(UTC)
    feed.put(db, feed.ALIVE, {"orders": True}, at)
    feed.put(db, feed.ACCOUNT, {"size": 10000, "cash": 5000, "free": 5000, "at_risk": 900, "unlimited": [],
                                "positions": len(items), "paper": True}, at)
    feed.put(db, feed.POSITIONS, {"items": list(items)}, at)
    db.commit()


def item(right, strike, quantity, price, cost, day="2027-01-29", symbol="SPY"):
    size = 100 if right else 1
    return {"symbol": symbol, "right": right, "strike": strike, "expiration": day if right else None,
            "multiplier": size, "quantity": quantity, "price": price, "value": quantity * size * price,
            "cost": cost, "pnl": quantity * (size * price - cost)}


def test_the_portfolio_measures_risk(db):
    hold(db, item("P", 490, -1, 5.0, 600), item("P", 480, 1, 3.5, 400), at=NOW)
    seen = portfolio.view(db, NOW, none)
    row = seen["positions"][0]
    assert row["strategy"] == "bull_put" and row["days"] == 32 and row["pnl"] == 50
    assert (row["max_profit"], row["max_loss"], row["break_evens"]) == (200, 800, [488.0])
    assert row["greeks"]["delta"] > 0 and row["greeks"]["theta"] > 0 > row["greeks"]["vega"]
    assert 50 < row["chance"] < 90
    assert any("8.0% of the portfolio" in a["text"] for a in row["alerts"])
    risk = seen["risk"]
    changes = {s["move"]: s["change"] for s in risk["stress"]}
    assert -850 < changes[-20] < changes[-5] < 0 < changes[5] and changes[0] == 0
    assert 0 < risk["bad_day"]["loss"] <= risk["bad_day"]["beyond"] and risk["by_symbol"][0]["pct"] == 8
    assert {(d["strike"], d["ibkr"], d["written"]) for d in seen["differences"]} == {(480, 1, 0), (490, -1, 0)}


def test_alerts_and_missing_facts(db):
    hold(db, item("C", 480, -1, 22.0, 300, "2026-12-30"), item("P", 100, 1, 1.0, 100, symbol="ZZZ"),
         item("", 0.0, 100, 500.0, 450), at=NOW)
    seen = portfolio.view(db, NOW, none)
    rows = {(r["symbol"], r["expiration"]): r for r in seen["positions"]}
    call = rows[("SPY", "2026-12-30")]
    said = " ".join(a["text"] for a in call["alerts"])
    assert call["strategy"] == "covered_call" and call["max_loss"] is None and "no limit" not in said
    assert "in the money" in said and "Expires in 2 days" in said
    assert rows[("ZZZ", "2027-01-29")]["greeks"] is None and seen["left_out"] == ["ZZZ"]
    assert rows[("SPY", None)]["greeks"]["delta"] == 100


def test_nothing_is_known_before_tws_connects(db):
    seen = portfolio.view(db, NOW, none)
    assert seen["account"] is None and seen["risk"] is None and seen["positions"] == [] == seen["differences"]


def test_returns_count_from_the_last_day(db):
    rows = [OwnerSnapshot(day=date(2026, 12, d), size=s, cash=0, at_risk=0, benchmark=b)
            for d, s, b in ((28, 10000, 500.0), (29, 11000, 505.0), (30, 9900, 495.0))]
    found = portfolio.returns(rows, 9900, date(2026, 12, 30))
    named = {p["name"]: p for p in found["periods"]}
    assert named["Today"]["pnl"] == -1100 and named["Today"]["full"]
    assert named["Since the start"]["pct"] == -1 and not named["This year"]["full"]
    assert found["drawdown_pct"] == 10 and found["curve"][-1]["spy"] == -1


def test_the_snapshot_of_a_day_is_replaced(db):
    for size in (100, 200):
        feed.save_snapshot(db, {"size": size, "cash": 1, "at_risk": 0}, NOW)
        db.commit()
    row = db.query(OwnerSnapshot).one()
    assert (row.size, row.benchmark, row.day) == (200, 500, date(2026, 12, 28))


def test_the_owner_writes_edits_notes_and_deletes(db, monkeypatch):
    monkeypatch.setattr(main, "utcnow", lambda: NOW)
    monkeypatch.setattr(main.chart, "close_on", none)
    main.app.dependency_overrides |= {auth.get_db: lambda: db, auth.current_user: lambda: None}
    key = str(uuid4())
    try:
        with TestClient(main.app) as site:
            assert site.post(f"/owner/transactions/{key}", json=written()).status_code == 200
            assert site.post(f"/owner/transactions/{uuid4()}", json=written()).status_code == 409
            row, = site.get("/owner/transactions").json()
            assert row["context"]["iv"] == 20
            assert (row["action"], row["price"], row["cash"]) == ("open", 1, 200)
            assert site.post(f"/owner/transactions/{key}", json=written(contracts=3)).status_code == 200
            assert site.post(f"/owner/notes/{key}", json={"text": "Support held"}).status_code == 200
            row, = site.get("/owner/transactions").json()
            assert row["contracts"] == 3 and row["note"] == "Support held" and row["context"]["iv"] == 20
            for wrong in ({"symbol": "NOPE"}, {"traded_on": "2026-12-29"}, {"expiration": "2026-12-01"},
                          {"contracts": 0}, {"legs": written()["legs"][:1] * 2}):
                assert site.post(f"/owner/transactions/{uuid4()}", json=written(**wrong)).status_code == 422
            assert site.get("/owner/portfolio").json()["account"] is None
            assert site.post(f"/owner/transactions/{key}/delete").status_code == 200
            assert site.post(f"/owner/transactions/{key}/delete").status_code == 404
            assert site.post("/owner/notes/none", json={"text": "x"}).status_code == 404
    finally:
        main.app.dependency_overrides.clear()


def test_the_owner_pages_need_a_login(db):
    main.app.dependency_overrides |= {auth.get_db: lambda: db}
    try:
        with TestClient(main.app) as site:
            for path in ("/owner/portfolio", "/owner/transactions"):
                assert site.get(path).status_code in (401, 403)
    finally:
        main.app.dependency_overrides.clear()


def test_positions_are_read_from_tws(db):
    contract = Fake(secType="OPT", symbol="SPY", right="P", strike=500.0, multiplier="100", currency="USD",
                    lastTradeDateOrContractMonth="20270129")
    tws = Fake(portfolio=lambda name: [
        Fake(contract=contract, position=-1, marketPrice=2.5, marketValue=-250, averageCost=300,
             unrealizedPNL=50)])
    assert feed.read_positions(tws) == [item("P", 500.0, -1.0, 2.5, 300.0)]
    assert db.get(FeedRow, feed.POSITIONS) is None
