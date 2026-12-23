from datetime import date, timedelta

import numpy as np
import pytest

from nalpha import bots


def make_day(day, path, vix1d=12.0):
    path = np.asarray(path, dtype=float)
    ends = np.append(path[1:], path[-1])
    bars = np.stack([path, np.maximum(path, ends), np.minimum(path, ends), ends], axis=1)
    return bots.Day(day, bars, np.full(bots.SLOTS, vix1d), np.full(bots.SLOTS, 15.0))


@pytest.fixture
def pricer():
    rng = np.random.default_rng(1)
    days = [make_day(date(2025, 1, 6) + timedelta(i), 6000 * np.exp(np.cumsum(rng.normal(0, 0.0012, 26))))
            for i in range(60)]
    return bots.Pricer(days)


def test_iron_fly_price_is_bounded_and_settles_exactly(pricer):
    day = make_day(date(2025, 6, 2), np.full(26, 6000.0))
    legs = bots.fly(6000, 30)
    values = [-pricer.value(legs, day, at, 0) for at in range(26)]
    assert 0 < values[-1] < values[0] < 30          # a quiet day only decays
    assert pricer.value(legs, day, bots.SLOTS, 0) == 0
    moved = make_day(date(2025, 6, 2), np.linspace(6000, 6100, 26))
    assert pricer.value(legs, moved, bots.SLOTS, 0) == -30


def test_loss_never_exceeds_the_stated_risk(pricer):
    quiet, crash = make_day(date(2025, 6, 2), np.full(26, 6000.0)), None
    crash = make_day(date(2025, 6, 3), np.linspace(5900, 5700, 26))
    trade = bots.wifly([quiet, crash], 0, pricer)
    assert trade.pnl == pytest.approx(-trade.risk)


def test_opening_range_sells_the_opposite_side(pricer):
    path = [6000, 6010, 6020, 5995, 6005, *np.linspace(6030, 6060, 21)]
    trade = bots.opening_range([make_day(date(2025, 6, 2), path)], 0, pricer)
    assert trade.pnl > 0 and trade.credit < 15
    assert bots.opening_range([make_day(date(2025, 6, 2), np.full(26, 6000.0))], 0, pricer) is None


def test_event_days_are_skipped(pricer):
    days = [make_day(date(2025, 6, 17), np.full(26, 6000.0)), make_day(date(2025, 6, 18), np.full(26, 6000.0))]
    assert bots.wifly(days, 0, pricer) is None  # FOMC on 18 June 2025
