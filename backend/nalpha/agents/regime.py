"""Market Regime: names the market environment. It informs, and does not change any trade."""
from __future__ import annotations

import numpy as np

from nalpha.data.market import Bars
from nalpha.domain import Report


class MarketRegime:
    name = "market_regime"

    def review(self, bars: Bars | None, iv: float | None, iv_history: np.ndarray) -> Report:
        if bars is None or len(bars) < 200 or iv is None or len(iv_history) < 60:
            return Report(self.name, "unknown", None, None, ["Not enough market history"])
        close, average = float(bars.close[-1]), float(bars.close[-200:].mean())
        middle = float(np.median(iv_history))
        trend = "rising" if close > average else "falling"
        mood = "nervous" if iv > middle else "calm"
        return Report(self.name, f"{trend}_{mood}", None, None, [
            f"The benchmark is {abs(close / average - 1):.1%} {'above' if close > average else 'below'} "
            "its 200-day average",
            f"Implied volatility is {iv:.0%}, against a one-year median of {middle:.0%}"],
            {"trend": trend, "volatility": mood})
