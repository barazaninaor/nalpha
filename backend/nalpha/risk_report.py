"""Risk report of a backtest: its hardest periods, where they came from, and how bad other orders could be.

It only describes a finished result. Nothing here changes a trading decision.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np

SIMULATIONS, BLOCK = 1000, 5  # five trading days in a row stay together, because losses come in clusters


def percent(value: float) -> float:
    return round(float(value) * 100, 2)


def drawdowns(values: np.ndarray) -> np.ndarray:
    return 1 - values / np.maximum.accumulate(values)


def worst_period(values: np.ndarray, spy: np.ndarray, days: Sequence[date], key: Callable[[date], Any]
                 ) -> dict[str, Any]:
    """The worst day, week or month: `key` names the period a day belongs to."""
    ends = [i for i in range(len(days)) if i + 1 == len(days) or key(days[i + 1]) != key(days[i])]
    starts = [0, *ends[:-1]]
    own = values[ends] / values[starts] - 1
    worst = int(own.argmin())
    return {"end": days[ends[worst]].isoformat(), "nalpha_pct": percent(own[worst]),
            "spy_pct": percent(spy[ends[worst]] / spy[starts[worst]] - 1)}


def under_water(values: np.ndarray, days: Sequence[date]) -> dict[str, dict[str, Any]]:
    """The deepest and the longest time below an earlier peak. They are often not the same one."""
    fall, spells, peak = drawdowns(values), [], 0
    for i in range(1, len(values)):
        back = fall[i] == 0
        if back or i == len(values) - 1:
            if i - peak > 1 or not back:
                spells.append({"start": days[peak].isoformat(), "end": days[i].isoformat(),
                               "recovered": bool(back), "days": (days[i] - days[peak]).days,
                               "depth_pct": percent(fall[peak:i + 1].max())})
            peak = i
    if not spells:
        return {}
    return {"deepest": max(spells, key=lambda s: s["depth_pct"]), "longest": max(spells, key=lambda s: s["days"])}


def reordered(values: np.ndarray) -> dict[str, float]:
    """Worst drawdown when the same history is drawn again in blocks of days. Seeded, so it repeats exactly."""
    returns = np.diff(values) / values[:-1]
    random, blocks = np.random.default_rng(0), int(np.ceil(len(returns) / BLOCK))
    starts = random.integers(0, max(len(returns) - BLOCK, 0) + 1, (SIMULATIONS, blocks))
    order = np.minimum(starts[:, :, None] + np.arange(BLOCK), len(returns) - 1).reshape(SIMULATIONS, -1)
    paths = np.cumprod(1 + returns[order[:, :len(returns)]], axis=1)
    paths = np.hstack([np.ones((SIMULATIONS, 1)), paths])
    worst = (1 - paths / np.maximum.accumulate(paths, axis=1)).max(axis=1)
    return {"typical_pct": percent(np.median(worst)), "bad_pct": percent(np.quantile(worst, 0.95)),
            "simulations": SIMULATIONS}


def parts(values: np.ndarray, options: np.ndarray) -> dict[str, Any]:
    """Splits the result between the option trades and the base. `options` is their running profit in dollars."""
    base = values - options
    sides = {"options": np.diff(options) / values[:-1], "base": np.diff(base) / values[:-1]}
    moving = all(side.std() > 0 for side in sides.values())
    lost = {name: side < 0 for name, side in sides.items()}
    return {
        "profit": {"options": round(float(options[-1] - options[0])), "base": round(float(base[-1] - base[0]))},
        "volatility_pct": {name: percent(side.std() * np.sqrt(252)) for name, side in sides.items()},
        "correlation": round(float(np.corrcoef(*sides.values())[0, 1]), 2) if moving else None,
        "both_lost_pct": percent((lost["options"] & lost["base"]).mean()),
    }


def years(values: np.ndarray, spy: np.ndarray, days: Sequence[date],
          opened: Sequence[date]) -> list[dict[str, Any]]:
    result, start = [], 0
    for i, day in enumerate(days):
        if i + 1 == len(days) or days[i + 1].year != day.year:
            result.append({"year": day.year, "nalpha_pct": percent(values[i] / values[start] - 1),
                           "spy_pct": percent(spy[i] / spy[start] - 1),
                           "trades": sum(d.year == day.year for d in opened)})
            start = i
    return result


def report(values: np.ndarray, options: np.ndarray, spy: np.ndarray, days: Sequence[date],
           opened: Sequence[date]) -> dict[str, Any]:
    return {
        "worst": {"day": worst_period(values, spy, days, lambda d: d),
                  "week": worst_period(values, spy, days, lambda d: d.isocalendar()[:2]),
                  "month": worst_period(values, spy, days, lambda d: (d.year, d.month))},
        "under_water": under_water(values, days),
        "reordered": reordered(values),
        "parts": parts(values, options),
        "years": years(values, spy, days, opened),
        "days_with_entries_pct": percent(len(set(opened)) / len(days)),
    }
