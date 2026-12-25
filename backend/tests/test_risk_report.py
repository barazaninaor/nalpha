from datetime import date, timedelta

import numpy as np
import pytest

from nalpha import risk_report

DAYS = [date(2025, 1, 6) + timedelta(days=i) for i in range(8)]


def test_deepest_and_longest_drawdown_are_told_apart():
    values = np.array([100, 80, 101, 100, 99, 100, 102, 101.0])
    found = risk_report.under_water(values, DAYS)
    assert found["deepest"] == {"start": "2025-01-06", "end": "2025-01-08", "recovered": True, "days": 2,
                                "depth_pct": 20.0}
    assert found["longest"]["days"] == 4 and found["longest"]["depth_pct"] == pytest.approx(1.98)


def test_a_drawdown_still_open_at_the_end_counts():
    found = risk_report.under_water(np.array([100, 110, 105, 104.0]), DAYS[:4])
    assert found["longest"]["recovered"] is False and found["longest"]["days"] == 2
    assert risk_report.under_water(np.array([100, 101, 102.0]), DAYS[:3]) == {}


def test_worst_week_starts_from_the_last_close_before_it():
    days = [date(2025, 1, 9), date(2025, 1, 10), date(2025, 1, 13), date(2025, 1, 14)]
    values = np.array([100, 100, 95, 90.0])
    week = risk_report.worst_period(values, values, days, lambda d: d.isocalendar()[:2])
    assert week == {"end": "2025-01-14", "nalpha_pct": -10.0, "spy_pct": -10.0}


def test_reordering_is_repeatable_and_a_rising_line_has_no_drawdown():
    walk = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0.0004, 0.005, 500))
    first = risk_report.reordered(walk)
    assert first == risk_report.reordered(walk) and 0 < first["typical_pct"] < first["bad_pct"]
    assert risk_report.reordered(np.linspace(100, 200, 50))["bad_pct"] == 0


def test_parts_add_up_to_the_whole():
    values, options = np.array([100, 103, 101, 106.0]), np.array([0, 1, 2, 1.0])
    split = risk_report.parts(values, options)
    assert split["profit"] == {"options": 1, "base": 5}
    assert risk_report.parts(values, np.zeros(4))["correlation"] is None


def test_years_join_without_gaps():
    days = [date(2024, 12, 30), date(2024, 12, 31), date(2025, 1, 2), date(2025, 1, 3)]
    values = np.array([100, 110, 121, 121.0])
    rows = risk_report.years(values, values, days, [date(2025, 1, 2)])
    assert [(r["year"], r["nalpha_pct"], r["trades"]) for r in rows] == [(2024, 10.0, 0), (2025, 10.0, 1)]
