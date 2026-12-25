"""Weekly and daily candles of one symbol, with a reading of the chart, for the pop-up Calculator.

The reading joins two sources that the bot's Technical Analyst already measures: the swing course (trend, weekly
chart, averages, breakouts, gaps, volume) and ChartSchool's rules. It describes the chart. In the backtests neither
of them forecast direction reliably, and the page says so.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
import yfinance as yf

from nalpha.agents.technical import ChartReader, LevelsMapper, TechnicalAnalyst, average_true_range
from nalpha.chain import NoOptions, remember
from nalpha.config import screener_symbols, strategy
from nalpha.data.market import Bars
from nalpha.data.yahoo import NEW_YORK, download_bars
from nalpha.screen import yahoo_name

FIELDS = ("open", "high", "low", "close", "volume")
_closes: dict[tuple[str, date], float] = {}  # a past close does not change
SHOWN = {"daily": 1260, "weekly": 520}  # five and ten years. The page starts with the newest part
NAMES = {"trend_structure": "Trend", "weekly_trend": "Weekly chart", "moving_averages": "Averages",
         "breakout": "Breakout", "gap": "Gap", "volume_confirmation": "Volume", "climax": "Climax candle"}
FAMILIES = {"trend": "Trend rules", "momentum": "Momentum rules", "pullback": "Pullback rules",
            "breakout": "Breakout rules", "volume": "Volume rules", "candles": "Candle rules"}


def weekly(bars: Bars, today: date) -> Bars:
    """Completed weeks only, like the swing course asks."""
    weeks = np.array([d.isocalendar()[0] * 100 + d.isocalendar()[1] for d in bars.days])
    starts = np.flatnonzero(np.diff(weeks, prepend=0))
    ends = np.append(starts[1:], len(weeks))
    if weeks[-1] == today.isocalendar()[0] * 100 + today.isocalendar()[1] and today.weekday() < 5:
        starts, ends = starts[:-1], ends[:-1]
    days = np.array([bars.days[i] for i in starts])
    weeks = list(zip(starts, ends, strict=True))
    return Bars(days, bars.open[starts], np.array([bars.high[a:b].max() for a, b in weeks]),
                np.array([bars.low[a:b].min() for a, b in weeks]), bars.close[ends - 1],
                np.array([bars.volume[a:b].sum() for a, b in weeks]))


def average(values: np.ndarray, days: int, last: int) -> list[float | None]:
    if len(values) < days:
        return [None] * min(last, len(values))
    means = np.convolve(values, np.ones(days) / days, "valid")
    return ([None] * (days - 1) + [round(float(m), 2) for m in means])[-last:]


def picture(bars: Bars, last: int, config: dict[str, Any], close: float) -> dict[str, Any]:
    """The candles, both averages, and the nearest support and resistance that were touched at least twice."""
    levels = []
    if len(bars) > config["technical"]["atr_days"] + 1:
        atr = average_true_range(bars, config["technical"]["atr_days"])
        zones = [z for z in LevelsMapper(config["technical"]).levels(bars, atr) if z["touches"] >= 2]
        below = sorted((z["price"] for z in zones if z["price"] < close), reverse=True)[:2]
        above = sorted(z["price"] for z in zones if z["price"] >= close)[:2]
        levels = [["Support", p] for p in below] + [["Resistance", p] for p in above]
    return {"candles": [[day.isoformat(), *(round(float(getattr(bars, f)[i]), 2) for f in FIELDS)]
                        for i, day in list(enumerate(bars.days))[-last:]],
            "sma50": average(bars.close, 50, last), "sma200": average(bars.close, 200, last), "levels": levels}


def side(value: float, limit: float) -> int:
    return 1 if value >= limit else -1 if value <= -limit else 0


def read(symbol: str, bars: Bars, config: dict[str, Any]) -> dict[str, Any]:
    recent = bars.upto(len(bars))
    report, signals = TechnicalAnalyst(config).review(symbol, recent)
    weights = config["analyst"]["weights"]
    swing = 100 * sum(w * signals[name].value for name, w in weights.items()) / sum(weights.values())
    rules = ChartReader().rules(symbol, recent)
    families = ChartReader.families(rules)
    chart = 100 * sum(rules.values()) / max(len(rules), 1)
    sides = side(swing, config["analyst"]["bullish_at"]), side(chart, 15)
    verdict = {2: "bullish", 1: "slightly bullish", 0: "no clear direction", -1: "slightly bearish",
               -2: "bearish"}[sum(sides)]
    if sides[0] * sides[1] < 0:
        verdict = "mixed"
    details = report.details
    return {"verdict": verdict, "lean": int(np.sign(sum(sides))), "swing": round(swing), "chart": round(chart),
            "signals": [{"name": NAMES[name], "value": round(float(s.value), 2), "note": s.note}
                        for name, s in signals.items() if name in NAMES],
            "families": [{"name": FAMILIES[name], "value": value,
                          "note": f"{sum(rules.get(r, 0) > 0 for r in names)} bullish, "
                                  f"{sum(rules.get(r, 0) < 0 for r in names)} bearish of {len(names)}"}
                         for name, value in families.items() if (names := _rules(name))],
            "atr_pct": details["atr_pct"], "relative_volume": details["relative_volume"]}


def _rules(family: str) -> list[str]:
    from nalpha.quant.indicators import FAMILIES as RULES
    return list(RULES[family])


def chart(symbol: str, load: Callable[..., dict[str, Bars]] = download_bars) -> dict[str, Any]:
    if symbol not in screener_symbols():
        raise NoOptions("This symbol is not in the Screener")

    def ask() -> dict[str, Any]:
        config, today = strategy(), datetime.now(UTC).astimezone(NEW_YORK).date()
        bars = load([yahoo_name(symbol)], "10y", today)[yahoo_name(symbol)]
        close = float(bars.close[-1])
        return {"daily": picture(bars, SHOWN["daily"], config, close),
                "weekly": picture(weekly(bars, today), SHOWN["weekly"], config, close),
                "reading": read(symbol, bars, config) if len(bars) >= 260 else None}
    return remember(("chart", symbol), ask, "Yahoo did not send the candles. Try again in a minute")


def close_on(symbol: str, day: date) -> float | None:
    """The closing price on a past day, or None if Yahoo does not have it. Decides how an expired option ended."""
    if (symbol, day) not in _closes:
        try:
            # Not adjusted for dividends: an option is settled at the price that really traded.
            bars = yf.Ticker(yahoo_name(symbol)).history(start=day, end=day + timedelta(days=1), auto_adjust=False)
            _closes[symbol, day] = float(bars["Close"].iloc[-1])
        except Exception:  # yfinance raises many unrelated types. It is asked again next time
            return None
    return _closes[symbol, day]
