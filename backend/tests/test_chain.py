from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from nalpha import chain
from nalpha.quant import black_scholes as bs


@pytest.fixture
def yahoo(monkeypatch):
    """One expiration a month away. Counts the requests."""
    asked = []
    day = datetime.now(UTC).date() + timedelta(days=30)

    def frame(right):
        rows = []
        for strike in (50.0, 95.0, 100.0, 105.0):
            value = bs.price(right, 100, strike, 30 / 365, 0.3, 0.04)
            rows.append({"strike": strike, "bid": round(value - 0.02, 2), "ask": round(value + 0.02, 2),
                         "openInterest": 10})
        return pd.DataFrame(rows)

    class Ticker:
        def __init__(self, name):
            self.name, self.options = name, (day.isoformat(),)

        def option_chain(self, _):
            asked.append(self.name)
            return SimpleNamespace(calls=frame("C"), puts=frame("P"),
                                   underlying={"regularMarketPrice": 100.0, "marketState": "REGULAR"})

    monkeypatch.setattr(chain.yf, "Ticker", Ticker)
    chain._known.clear()
    yield day, asked
    chain._known.clear()


def test_the_board_has_real_quotes_near_the_price_and_is_remembered(yahoo):
    day, asked = yahoo
    board = chain.board("SPX", day)
    assert board["spot"] == 100 and board["open"] and {q[1] for q in board["quotes"]} == {95, 100, 105}
    assert all(q[4] == pytest.approx(0.3, abs=0.02) for q in board["quotes"])
    chain.board("SPX", day)
    assert asked == ["^SPX"]


def test_unknown_symbols_and_days_are_refused(yahoo):
    with pytest.raises(chain.NoOptions):
        chain.expirations("NOPE")
    with pytest.raises(chain.NoOptions):
        chain.board("SPY", date(2020, 1, 17))


def test_an_empty_answer_is_an_error_and_is_asked_again(monkeypatch):
    chain._known.clear()
    answers = iter([(), ("2027-01-29",)])
    monkeypatch.setattr(chain.yf, "Ticker", lambda name: type("Yahoo", (), {"options": next(answers)}))
    with pytest.raises(chain.NoOptions):
        chain.expirations("AAPL")
    assert chain.expirations("AAPL") == ["2027-01-29"]
    chain._known.clear()
