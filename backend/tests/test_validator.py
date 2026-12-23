from datetime import date, timedelta

import numpy as np
import pytest

from nalpha.agents import validator
from nalpha.agents.regime import MarketRegime
from nalpha.backtest import falling_months
from tests.conftest import make_bars


def dated(pnl):
    return [(date(2025, 1, 1) + timedelta(i), float(p)) for i, p in enumerate(pnl)]


def failed(result):
    return {c["name"] for c in result["checks"] if not c["passed"]}


def test_steady_edge_is_supported():
    assert validator.review(dated([100, -60] * 100))["verdict"] == "supported"


@pytest.mark.parametrize("pnl,problem", [
    ([100, -60] * 20, "Enough trades"),
    ([200, -60] * 60 + [40, -60] * 60, "Profitable in both halves"),
    ([-10] * 195 + [900] * 5, "Not carried by a few trades"),
    ([1000, -980] * 60, "Unlikely to be luck"),
    ([100, -60] * 60, "Unlikely to be luck"),
])
def test_weak_evidence_is_not_supported(pnl, problem):
    result = validator.review(dated(pnl))
    assert result["verdict"] == "unproven" and problem in failed(result)


def test_losses_are_rejected_and_order_comes_from_dates():
    assert validator.review(dated([-1] * 150))["verdict"] == "rejected"
    trades = dated([100, -60] * 100)
    assert validator.review(trades[::-1]) == validator.review(trades)


def test_regime_names_trend_and_volatility():
    history = np.full(252, 0.15)
    up, down = make_bars(np.linspace(100, 200, 300)), make_bars(np.linspace(200, 100, 300))
    assert MarketRegime().review(up, 0.12, history).verdict == "rising_calm"
    assert MarketRegime().review(down, 0.30, history).verdict == "falling_nervous"
    assert MarketRegime().review(None, 0.30, history).verdict == "unknown"


def test_riding_the_market_is_not_an_edge():
    good = dated([100, -60] * 100)
    assert validator.review(good, sharpe=(1.5, 1.2))["verdict"] == "supported"
    assert "Better than holding the market" in failed(validator.review(good, sharpe=(0.7, 1.2)))
    assert "Survives cheaper options" in failed(validator.review(good, cheaper=-5))


def test_falling_months_compare_with_the_market():
    days = [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31), date(2025, 4, 1)]
    result = falling_months(np.array([100, 101, 103.02, 103.02]), np.array([100, 90, 99.0, 99.0]), days)
    assert result == {"months": 1, "average_pct": 1.0, "market_pct": -10.0, "winning_pct": 100.0}
