from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from nalpha import screen
from nalpha.db import Base, IvHistory
from nalpha.service import iv_histories

TODAY = date(2026, 12, 28)


def stored(*series):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine)
    for symbol, values in series:
        for i, iv in enumerate(values):
            db.add(IvHistory(symbol=symbol, day=TODAY - timedelta(days=len(values) - i), iv=iv, source="ibkr"))
    db.flush()
    return db


def test_one_absurd_day_is_not_the_high_of_the_year():
    calm = [0.2, 0.3, 0.35, 0.33, 0.31]
    with stored(("QQQ", [*calm, 1.26, 0.24, 0.22, 0.23]), ("OK", calm)) as db:
        year = pytest.approx([0.2, 0.35])
        assert screen.iv_ranges(db, TODAY, 5) == {"QQQ": year, "OK": year}
        assert 1.26 not in iv_histories(db, TODAY)["QQQ"] and len(iv_histories(db, TODAY)["QQQ"]) == 8


def test_real_rises_stay():
    with stored(("LASTS", [0.2, 0.2, 0.2, 0.6, 0.55, 0.5, 0.3]), ("NEWEST", [0.2, 0.2, 0.2, 0.6])) as db:
        highs = {symbol: high for symbol, (_, high) in screen.iv_ranges(db, TODAY, 1).items()}
        assert highs == {"LASTS": 0.6, "NEWEST": 0.6}
