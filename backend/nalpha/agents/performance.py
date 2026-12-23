"""Performance Reviewer: does the evidence support the method?"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from nalpha.domain import Position


def _summary(trades: list[Position]) -> dict[str, Any]:
    results = [p.realized_pnl or 0.0 for p in trades]
    wins, losses = [r for r in results if r > 0], [r for r in results if r <= 0]
    return {
        "trades": len(trades),
        "pnl": round(sum(results), 2),
        "win_rate": round(len(wins) / len(trades) * 100, 1),
        "predicted_pop": round(sum(p.pop for p in trades) / len(trades) * 100, 1),
        "average_win": round(sum(wins) / len(wins), 2) if wins else 0.0,
        "average_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "profit_factor": round(sum(wins) / -sum(losses), 2) if losses and sum(losses) < 0 else None,
        "average_days": round(sum((p.closed_on - p.opened_on).days for p in trades) / len(trades), 1),
    }


def _by(trades: list[Position], key: Callable[[Position], str]) -> dict[str, Any]:
    return {name: _summary([p for p in trades if key(p) == name]) for name in sorted({key(p) for p in trades})}


def by_regime(positions: Iterable[Position], regimes: dict[Any, str]) -> dict[str, Any]:
    """Results by the market regime on the day each trade was opened."""
    trades = [p for p in positions if p.status == "closed" and p.closed_on]
    return _by(trades, lambda p: regimes.get(p.opened_on, "unknown"))


def review(positions: Iterable[Position]) -> dict[str, Any]:
    trades = [p for p in positions if p.status == "closed" and p.closed_on]
    if not trades:
        return {"overall": None, "by_strategy": {}, "by_group": {}, "by_direction": {}, "forecast": None}
    calls = [p for p in trades if p.direction in ("bullish", "bearish")]
    right = [p for p in calls if (p.spot - p.entry_spot) * (1 if p.direction == "bullish" else -1) > 0]
    return {
        "overall": _summary(trades),
        "by_strategy": _by(trades, lambda p: p.strategy),
        "by_group": _by(trades, lambda p: p.group),
        "by_direction": _by(trades, lambda p: p.direction),
        "forecast": {"calls": len(calls), "correct_pct": round(len(right) / len(calls) * 100, 1)}
        if calls else None,
    }
