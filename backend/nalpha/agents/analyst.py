"""Analyst: turns chart measurements and the stock's identity into a direction forecast."""
from __future__ import annotations

from typing import Any

from nalpha.agents.technical import ChartReader, Signal
from nalpha.domain import Report


class IdentityProfiler:
    """The course's "identity card": how wild is this symbol by nature?"""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def profile(self, technical: dict[str, Any], beta: float) -> tuple[str, list[str]]:
        traits = []
        atr, year_range = technical["atr_pct"], technical["year_high"] / technical["year_low"]
        if atr >= self.config["aggressive_atr_pct"]:
            traits.append(f"moves {atr:.1f}% a day on average")
        if year_range >= self.config["wide_year_range"]:
            traits.append(f"52-week high is {year_range:.1f}x the low")
        if beta >= self.config["aggressive_beta"]:
            traits.append(f"beta {beta:.1f}")
        if atr >= self.config["speculative_atr_pct"] or len(traits) == 3:
            return "speculative", traits
        if len(traits) >= 1:
            return "aggressive", traits
        return ("calm" if atr < 1.2 else "normal"), traits


class Analyst:
    name = "analyst"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["analyst"]
        self.identity = IdentityProfiler(self.config["identity"])

    def review(self, symbol: str, technical: dict[str, Any], signals: dict[str, Signal], beta: float,
               rules: dict[str, float] | None = None) -> Report:
        weights = self.config["weights"]
        parts = {name: weights[name] * signals[name].value for name in weights}
        score = 100 * sum(parts.values()) / sum(weights.values())
        strength = sum(abs(v) for v in parts.values())
        agreement = abs(sum(parts.values())) / strength if strength else 0.0
        direction = ("bullish" if score >= self.config["bullish_at"]
                     else "bearish" if score <= self.config["bearish_at"] else "neutral")
        identity, traits = self.identity.profile(technical, beta)
        # The course: two or three key factors are enough to explain a view.
        top = sorted((n for n in parts if parts[n]), key=lambda n: abs(parts[n]), reverse=True)[:3]
        reasons = [signals[n].note for n in top] or ["No signal stands out"]
        timing = self.config.get("chart_timing")  # backtest experiments only
        side = 1 if score > 0 else -1
        if timing and direction != "neutral" and not ChartReader.confirms(side, timing, rules or {}):
            direction = "neutral"
            reasons.append("The chart rules do not confirm the direction")
        if traits:
            reasons.append(f"Identity: {identity} ({', '.join(traits)})")
        return Report(self.name, direction, symbol, round(score, 1), reasons,
                      {"agreement": round(agreement, 2), "identity": identity, "beta": round(beta, 2),
                       "contributions": {n: round(v, 1) for n, v in parts.items()}})
