"""Technical Analyst: measures the chart using completed candles. Gives no opinion.

Each reader returns a signal from -1 (bearish) to +1 (bullish) with a plain explanation.
Definitions follow the swing course, including where they differ from common usage.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from nalpha.data.market import Bars
from nalpha.domain import Report
from nalpha.quant import indicators


@dataclass
class Signal:
    value: float
    note: str
    facts: dict[str, Any] = field(default_factory=dict)


def average_true_range(bars: Bars, days: int) -> float:
    previous = bars.close[-days - 1:-1]
    high, low = bars.high[-days:], bars.low[-days:]
    return float(np.maximum(high - low, np.maximum(abs(high - previous), abs(low - previous))).mean())


def swing_points(values: np.ndarray, window: int, highs: bool) -> np.ndarray:
    """Indexes that are the extreme of the `window` bars on each side."""
    if len(values) < 2 * window + 1:
        return np.array([], dtype=int)
    view = np.lib.stride_tricks.sliding_window_view(values, 2 * window + 1)
    extreme = view.max(axis=1) if highs else view.min(axis=1)
    found = np.flatnonzero(view[:, window] == extreme) + window
    # Equal extremes close together are one swing point, not two.
    return found[np.diff(found, prepend=-window - 1) > window]


class TrendReader:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def structure(self, bars: Bars) -> Signal:
        window = self.config["swing_window"]
        tops = bars.high[swing_points(bars.high, window, True)][-2:]
        bottoms = bars.low[swing_points(bars.low, window, False)][-2:]
        if len(tops) < 2 or len(bottoms) < 2:
            return Signal(0, "Not enough swing points to read a trend")
        if tops[1] > tops[0] and bottoms[1] > bottoms[0]:
            return Signal(1, "Higher highs and higher lows")
        if tops[1] < tops[0] and bottoms[1] < bottoms[0]:
            return Signal(-1, "Lower highs and lower lows")
        return Signal(0, "Mixed highs and lows, no clear trend")

    def weekly(self, bars: Bars) -> Signal:
        keys = [d.isocalendar()[:2] for d in bars.days]
        closes = [bars.close[i] for i in range(len(keys)) if i + 1 == len(keys) or keys[i + 1] != keys[i]]
        if bars.days[-1].weekday() < 4:
            closes = closes[:-1]  # this week is not finished
        if len(closes) < 15:
            return Signal(0, "Not enough weekly candles")
        average, earlier = np.mean(closes[-10:]), np.mean(closes[-14:-4])
        above, rising = closes[-1] > average, average > earlier
        if above and rising:
            return Signal(1, "Weekly close is above a rising 10-week average")
        if not above and not rising:
            return Signal(-1, "Weekly close is below a falling 10-week average")
        return Signal(0, "Weekly chart is undecided")

    def averages(self, bars: Bars) -> Signal:
        fast_days, slow_days = self.config["sma_fast"], self.config["sma_slow"]
        close = bars.close
        fast, slow = close[-fast_days:].mean(), close[-slow_days:].mean()
        gap_before = close[-fast_days - 10:-10].mean() - close[-slow_days - 10:-10].mean()
        widening = np.sign((fast - slow) - gap_before)
        value = 0.4 * np.sign(close[-1] - fast) + 0.4 * np.sign(fast - slow) + 0.2 * widening
        side = "above" if close[-1] > fast else "below"
        order = "above" if fast > slow else "below"
        return Signal(float(value), f"Price is {side} the {fast_days}-day average, which is {order} the "
                                    f"{slow_days}-day", {"sma_fast": round(float(fast), 2),
                                                         "sma_slow": round(float(slow), 2)})


class LevelsMapper:
    """Support and resistance are zones. Quality comes from touches and age."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def levels(self, bars: Bars, atr: float) -> list[dict[str, Any]]:
        look, window = self.config["level_lookback"], self.config["swing_window"]
        high, low = bars.high[-look:], bars.low[-look:]
        points = sorted([(float(high[i]), int(i)) for i in swing_points(high, window, True)]
                        + [(float(low[i]), int(i)) for i in swing_points(low, window, False)])
        zones: list[list[tuple[float, int]]] = []
        for point in points:
            if zones and point[0] - zones[-1][0][0] <= self.config["level_tolerance_atr"] * atr:
                zones[-1].append(point)
            else:
                zones.append([point])
        return [{"price": round(sum(p for p, _ in z) / len(z), 2), "touches": len(z),
                 "age": len(high) - min(i for _, i in z), "last": len(high) - max(i for _, i in z)}
                for z in zones]


class BreakoutDetector:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def read(self, bars: Bars, levels: list[dict[str, Any]], relative_volume: np.ndarray,
             trend: float) -> Signal:
        close, recent = bars.close, 5
        found: Signal | None = None
        for level in levels:
            if level["last"] <= recent:  # the level must exist before the move that breaks it
                continue
            price, before = level["price"], close[-recent - 1]
            for direction in (1, -1):
                if (before - price) * direction <= 0 < (close[-1] - price) * direction:
                    beyond = (close[-recent:] - price) * direction > 0
                    day = int(np.argmax(beyond)) - recent
                    strong = relative_volume[day] >= self.config["breakout_rel_volume"]
                    size = (0.7 if strong else 0.2) + 0.1 * min(level["touches"] - 1, 3)
                    if found is None or size > abs(found.value):
                        word = "Breakout above" if direction > 0 else "Breakdown below"
                        volume = "on heavy volume" if strong else "without volume confirmation"
                        found = Signal(direction * size, f"{word} {price} ({level['touches']} touches) {volume}",
                                       {"level": price})
        if found:
            return found
        days = self.config["consolidation_days"]
        now = bars.high[-days:].max() - bars.low[-days:].min()
        prior = bars.high[-3 * days:-days].max() - bars.low[-3 * days:-days].min()
        if prior > 0 and now / prior < self.config["consolidation_ratio"] and trend:
            side = "an uptrend" if trend > 0 else "a downtrend"
            return Signal(0.5 * trend, f"Flag: tight consolidation inside {side}")
        return Signal(0, "No breakout")


class GapReader:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def read(self, bars: Bars, trend: float) -> Signal:
        for i in range(-1, -11, -1):
            previous = bars.close[i - 1]
            gap = (bars.open[i] / previous - 1) * 100
            if abs(gap) < self.config["gap_min_pct"]:
                continue
            direction = 1 if gap > 0 else -1
            facts = {"gap_pct": round(float(gap), 1)}
            if (bars.close[-1] - previous) * direction <= 0:
                return Signal(0, f"A {gap:+.1f}% gap has been filled", facts)
            span = bars.high[i] - bars.low[i]
            location = (bars.close[i] - bars.low[i]) / span if span > 0 else 0.5
            held = location >= 0.5 if direction > 0 else location <= 0.5
            with_trend = trend * direction > 0
            value = direction * (1.0 if with_trend and held else 0.6 if with_trend else 0.3)
            return Signal(value, f"{gap:+.1f}% gap {'with' if with_trend else 'against'} the trend, "
                                 f"{'holding' if held else 'closing weak'}", facts)
        return Signal(0, "No meaningful gap in 10 days")


class VolumeReader:
    def confirmation(self, bars: Bars) -> Signal:
        change = np.diff(bars.close[-21:])
        volume = bars.volume[-20:]
        up, down = volume[change > 0], volume[change < 0]
        if not len(up) or not len(down) or down.mean() <= 0:
            return Signal(0, "Volume is one-sided")
        ratio = float(up.mean() / down.mean())
        value = float(np.clip((ratio - 1) * 2, -1, 1))
        side = "rising" if ratio > 1 else "falling"
        return Signal(value, f"More volume on {side} days ({ratio:.2f}x)", {"up_down_volume": round(ratio, 2)})

    def climax(self, bars: Bars) -> Signal:
        year = slice(-252, None)
        peak = int(np.argmax(bars.volume[year])) - len(bars.volume[year])
        if peak < -5:
            return Signal(0, "No climax candle")
        span = bars.high[peak] - bars.low[peak]
        location = (bars.close[peak] - bars.low[peak]) / span if span > 0 else 0.5
        if bars.high[peak] >= bars.high[year].max() * 0.99 and location < 0.35:
            return Signal(-1, "Record volume at the high with a weak close: distribution")
        if bars.low[peak] <= bars.low[year].min() * 1.01 and location > 0.65:
            return Signal(1, "Record volume at the low with a strong close: capitulation")
        return Signal(0, "Record volume, but not at an extreme")


def candles(bars: Bars) -> pd.DataFrame:
    return pd.DataFrame({f: getattr(bars, f) for f in ("open", "high", "low", "close", "volume")},
                        index=pd.DatetimeIndex(bars.days), dtype=float)


class ChartReader:
    """ChartSchool's rules, summed up by family.

    Tested on 37 symbols since 2004, no rule forecast direction both before and after 2016. So they are
    reported, and used to time entries only in backtest experiments.
    """

    def __init__(self) -> None:
        self.history: dict[str, pd.DataFrame] = {}  # filled by the backtest, which would repeat the work daily

    def rules(self, symbol: str, bars: Bars) -> dict[str, float]:
        table = self.history.get(symbol)
        if table is None:
            table = indicators.compute(candles(bars))
        row = table.loc[pd.Timestamp(bars.days[-1])]
        return {str(name): round(float(value), 2) for name, value in row.items() if not np.isnan(value)}

    @staticmethod
    def families(rules: dict[str, float]) -> dict[str, float]:
        """The average of each family. Averages, because rules of one family mostly repeat each other."""
        found = {f: [rules[n] for n in names if n in rules] for f, names in indicators.FAMILIES.items()}
        return {f: round(sum(v) / len(v), 2) for f, v in found.items() if v}

    @staticmethod
    def confirms(direction: int, timing: str, rules: dict[str, float]) -> bool:
        """agree: trend and momentum point the same way and the price is not stretched.
        dip: the trend points the same way and at least one pullback rule fires."""
        family = {f: v * direction for f, v in ChartReader.families(rules).items()}
        if family.get("trend", 0) < 0.5:
            return False
        if timing == "dip":
            return any(rules.get(n, 0) * direction > 0 for n in indicators.FAMILIES["pullback"])
        return family.get("momentum", 0) >= 0.25 and family.get("pullback", 0) >= 0

    def review(self, symbol: str, bars: Bars) -> tuple[list[str], dict[str, Any]]:
        rules = self.rules(symbol, bars)
        families = self.families(rules)
        state, rank = indicators.volatility_state(candles(bars))
        notes = [f"Chart rules, {f}: {'bullish' if v > 0 else 'bearish'} ({v:+.2f})"
                 for f, v in families.items() if abs(v) >= 0.3]
        if state == "narrow":
            notes.append(f"Bands are at their narrowest of the year (rank {rank:.0f}): larger moves often follow")
        if state == "wide":
            notes.append(f"Bands are at their widest of the year (rank {rank:.0f}): moves often calm down")
        return notes, {"rules": rules, "families": families, "volatility": state, "band_rank": round(rank)}


class TechnicalAnalyst:
    name = "technical_analyst"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["technical"]
        self.volume_days = config["screener"]["avg_volume_days"]
        self.trend, self.levels = TrendReader(self.config), LevelsMapper(self.config)
        self.breakouts, self.gaps = BreakoutDetector(self.config), GapReader(self.config)
        self.volume = VolumeReader()
        self.charts = ChartReader()

    def review(self, symbol: str, bars: Bars) -> tuple[Report, dict[str, Signal]]:
        close = float(bars.close[-1])
        atr = average_true_range(bars, self.config["atr_days"])
        structure = self.trend.structure(bars)
        levels = self.levels.levels(bars, atr)
        average = bars.volume[-self.volume_days - 5:-5].mean()
        relative = bars.volume[-5:] / average if average > 0 else np.ones(5)
        signals = {
            "trend_structure": structure,
            "weekly_trend": self.trend.weekly(bars),
            "moving_averages": self.trend.averages(bars),
            "breakout": self.breakouts.read(bars, levels, relative, structure.value),
            "gap": self.gaps.read(bars, structure.value),
            "volume_confirmation": self.volume.confirmation(bars),
            "climax": self.volume.climax(bars),
        }
        supports = [z for z in levels if z["price"] < close]
        resistances = [z for z in levels if z["price"] >= close]
        details = {
            "close": round(close, 2), "atr": round(atr, 2), "atr_pct": round(atr / close * 100, 2),
            "relative_volume": round(float(relative[-1]), 2),
            "year_high": round(float(bars.high[-252:].max()), 2),
            "year_low": round(float(bars.low[-252:].min()), 2),
            "support": max(supports, key=lambda z: z["price"], default=None),
            "resistance": min(resistances, key=lambda z: z["price"], default=None),
            "signals": {k: {"value": round(s.value, 2), "note": s.note, **s.facts} for k, s in signals.items()},
        }
        notes = [s.note for s in signals.values() if s.value]
        if self.config["chart_rules"]:
            extra, details["charts"] = self.charts.review(symbol, bars)
            notes += extra
        return Report(self.name, "measured", symbol, None, notes, details), signals
