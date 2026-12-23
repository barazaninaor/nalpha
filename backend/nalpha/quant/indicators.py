"""Chart rules described by ChartSchool (chartschool.stockcharts.com), written as formulas.

Every rule takes completed daily candles and returns one value per day, from -1 (bearish) to +1 (bullish).
Rules are grouped by what they measure: rules in one family repeat the same information, so agreement
between families counts for more than agreement inside one.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

Rule = Callable[[pd.DataFrame], pd.Series]
FAMILIES: dict[str, dict[str, Rule]] = {"trend": {}, "momentum": {}, "pullback": {}, "breakout": {}, "volume": {},
                                        "candles": {}}


def rule(family: str) -> Callable[[Rule], Rule]:
    def add(function: Rule) -> Rule:
        FAMILIES[family][function.__name__] = function
        return function
    return add


def ema(x: pd.Series, days: int) -> pd.Series:
    return x.ewm(span=days, adjust=False, min_periods=days).mean()


def wilder(x: pd.Series, days: int) -> pd.Series:
    return x.ewm(alpha=1 / days, adjust=False, min_periods=days).mean()


def true_range(b: pd.DataFrame) -> pd.Series:
    before = b.close.shift()
    return pd.concat([b.high - b.low, (b.high - before).abs(), (b.low - before).abs()], axis=1).max(axis=1)


def rsi(x: pd.Series, days: int) -> pd.Series:
    change = x.diff()
    up, down = wilder(change.clip(lower=0), days), wilder(-change.clip(upper=0), days)
    return 100 * up / (up + down)


def stochastic(b: pd.DataFrame, days: int, smooth: int = 1) -> pd.Series:
    low, high = b.low.rolling(days).min(), b.high.rolling(days).max()
    return (100 * (b.close - low) / (high - low)).rolling(smooth).mean()


def cci(b: pd.DataFrame, days: int) -> pd.Series:
    typical = (b.high + b.low + b.close) / 3
    mean = typical.rolling(days).mean()
    deviation = sum((typical.shift(i) - mean).abs() for i in range(days)) / days
    return (typical - mean) / (0.015 * deviation)


def adx(b: pd.DataFrame, days: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    up, down = b.high.diff(), -b.low.diff()
    tr = wilder(true_range(b), days)
    plus = 100 * wilder(up.where((up > down) & (up > 0), 0.0), days) / tr
    minus = 100 * wilder(down.where((down > up) & (down > 0), 0.0), days) / tr
    return wilder(100 * (plus - minus).abs() / (plus + minus), days), plus, minus


def percent_b(x: pd.Series) -> pd.Series:
    mean, sd = x.rolling(20).mean(), x.rolling(20).std(ddof=0)
    return (x - mean + 2 * sd) / (4 * sd)


def macd_histogram(x: pd.Series) -> pd.Series:
    line = ema(x, 12) - ema(x, 26)
    return line - ema(line, 9)


def money_flow_index(b: pd.DataFrame, days: int = 14) -> pd.Series:
    typical = (b.high + b.low + b.close) / 3
    flow = typical * b.volume
    up = flow.where(typical.diff() > 0, 0.0).rolling(days).sum()
    return 100 * up / flow.rolling(days).sum()


def squeeze(b: pd.DataFrame) -> pd.Series:
    """TTM Squeeze: Bollinger Bands lie inside the Keltner Channel."""
    return 2 * b.close.rolling(20).std(ddof=0) < 1.5 * true_range(b).rolling(20).mean()


def sides(bullish: pd.Series, bearish: pd.Series) -> pd.Series:
    return bullish.astype(float) - bearish.astype(float)


def recent(x: pd.Series, days: int) -> pd.Series:
    return x.astype(float).rolling(days, min_periods=1).max() > 0


# Trend

@rule("trend")
def ema_alignment(b: pd.DataFrame) -> pd.Series:
    fast, middle, slow = ema(b.close, 20), ema(b.close, 50), ema(b.close, 200)
    return (np.sign(fast - middle) + np.sign(middle - slow)) / 2


@rule("trend")
def ema_votes(b: pd.DataFrame) -> pd.Series:
    return sum(np.sign(ema(b.close, 50) - ema(b.close, d)) for d in (125, 150, 175, 200)) / 4


@rule("trend")
def slope_votes(b: pd.DataFrame) -> pd.Series:
    x = np.log(b.close)
    return sum(np.sign(x.rolling(d).mean() - x.rolling(d).mean().shift(5)) for d in (50, 75, 100, 125)) / 4


@rule("trend")
def aroon(b: pd.DataFrame) -> pd.Series:
    up = b.high.rolling(26).apply(np.argmax, raw=True) * 4
    down = b.low.rolling(26).apply(np.argmin, raw=True) * 4
    return sides((up > down) & (up > 50), (down > up) & (down > 50))


@rule("trend")
def directional_movement(b: pd.DataFrame) -> pd.Series:
    strength, plus, minus = adx(b)
    return np.sign(plus - minus).where(strength > 20, 0.0)


@rule("trend")
def ichimoku_cloud(b: pd.DataFrame) -> pd.Series:
    def middle(days: int) -> pd.Series:
        return (b.high.rolling(days).max() + b.low.rolling(days).min()) / 2
    first, second = ((middle(9) + middle(26)) / 2).shift(26), middle(52).shift(26)
    return sides(b.close > np.maximum(first, second), b.close < np.minimum(first, second))


# Momentum

@rule("momentum")
def macd_v(b: pd.DataFrame) -> pd.Series:
    line = 100 * (ema(b.close, 12) - ema(b.close, 26)) / wilder(true_range(b), 26)
    signal = ema(line, 9)
    return sides((line > 50) & (line < 150) & (line > signal), (line < -50) & (line > -150) & (line < signal))


@rule("momentum")
def macd_direction(b: pd.DataFrame) -> pd.Series:
    return np.sign(macd_histogram(b.close))


@rule("momentum")
def rsi_centerline(b: pd.DataFrame) -> pd.Series:
    return ((rsi(b.close, 14) - 50) / 20).clip(-1, 1)


@rule("momentum")
def rate_of_change(b: pd.DataFrame) -> pd.Series:
    """Six-month change, in units of the symbol's own volatility."""
    x = np.log(b.close)
    return (x.diff(125) / (x.diff().rolling(125).std() * 125 ** 0.5)).clip(-1, 1)


@rule("momentum")
def technical_rank(b: pd.DataFrame) -> pd.Series:
    """The parts of the StockCharts Technical Rank that need no ranking against other symbols."""
    x = b.close
    parts = 0.3 * np.sign(x - ema(x, 200)) + 0.3 * np.sign(x.diff(125)) + 0.15 * np.sign(x - ema(x, 50))
    return parts + 0.15 * np.sign(x.diff(20)) + 0.1 * ((rsi(x, 14) - 50) / 20).clip(-1, 1)


@rule("momentum")
def near_year_high(b: pd.DataFrame) -> pd.Series:
    low, high = b.low.rolling(252).min(), b.high.rolling(252).max()
    return 2 * (b.close - low) / (high - low) - 1


# Pullbacks inside a trend, and extremes

@rule("pullback")
def rsi_2(b: pd.DataFrame) -> pd.Series:
    average, value = b.close.rolling(200).mean(), rsi(b.close, 2)
    return sides((b.close > average) & (value < 10), (b.close < average) & (value > 90))


@rule("pullback")
def cci_correction(b: pd.DataFrame) -> pd.Series:
    """The weekly CCI is measured over the same span in days."""
    slow, fast = cci(b, 100), cci(b, 20)
    bias = pd.Series(np.where(slow > 100, 1.0, np.where(slow < -100, -1.0, np.nan)), b.index).ffill()
    return sides((bias > 0) & (fast < -100), (bias < 0) & (fast > 100))


@rule("pullback")
def moving_momentum(b: pd.DataFrame) -> pd.Series:
    bias = b.close.rolling(20).mean() - b.close.rolling(150).mean()
    k, turn = stochastic(b, 14, 3), macd_histogram(b.close)
    return sides((bias > 0) & recent(k < 20, 10) & (turn > 0), (bias < 0) & recent(k > 80, 10) & (turn < 0))


@rule("pullback")
def band_extreme(b: pd.DataFrame) -> pd.Series:
    value = percent_b(b.close)
    return sides(value < 0, value > 1)


@rule("pullback")
def rsi_extreme(b: pd.DataFrame) -> pd.Series:
    value = rsi(b.close, 14)
    return sides(value < 30, value > 70)


# Breakouts

@rule("breakout")
def price_channel(b: pd.DataFrame) -> pd.Series:
    return sides(recent(b.close > b.high.rolling(20).max().shift(), 3),
                 recent(b.close < b.low.rolling(20).min().shift(), 3))


@rule("breakout")
def stochastic_pop(b: pd.DataFrame) -> pd.Series:
    quiet = recent(adx(b)[0] < 20, 5)
    busy = recent(b.volume > b.volume.rolling(250).mean(), 3)
    slow, fast = stochastic(b, 70), stochastic(b, 14)
    return sides(quiet & busy & (slow > 50) & (fast > 80), quiet & busy & (slow < 50) & (fast < 20))


@rule("breakout")
def squeeze_release(b: pd.DataFrame) -> pd.Series:
    now = squeeze(b)
    fired = recent(now.shift(fill_value=False) & ~now, 5)
    middle = (b.high.rolling(20).max() + b.low.rolling(20).min()) / 2
    return np.sign(b.close - (middle + b.close.rolling(20).mean()) / 2).where(fired, 0.0)


# Volume

@rule("volume")
def chaikin_money_flow(b: pd.DataFrame) -> pd.Series:
    span = (b.high - b.low).replace(0, np.nan)
    flow = ((2 * b.close - b.low - b.high) / span).fillna(0) * b.volume
    value = flow.rolling(20).sum() / b.volume.rolling(20).sum()
    return sides(value > 0.05, value < -0.05)


@rule("volume")
def on_balance_volume(b: pd.DataFrame) -> pd.Series:
    total = (np.sign(b.close.diff()) * b.volume).cumsum()
    return np.sign(total - total.rolling(50).mean())


@rule("volume")
def band_money_flow(b: pd.DataFrame) -> pd.Series:
    value, flow = percent_b(b.close), money_flow_index(b)
    return sides((value > 0.8) & (flow > 80), (value < 0.2) & (flow < 20))


@rule("volume")
def force_index(b: pd.DataFrame) -> pd.Series:
    return np.sign(ema(b.close.diff() * b.volume, 13))


# Candlesticks, only at a one-month extreme as ChartSchool requires a trend to reverse

@rule("candles")
def engulfing(b: pd.DataFrame) -> pd.Series:
    o, c = b.open.shift(), b.close.shift()
    low = recent(b.low <= b.low.rolling(20).min(), 2)
    high = recent(b.high >= b.high.rolling(20).max(), 2)
    return sides(low & (c < o) & (b.close > o) & (b.open < c), high & (c > o) & (b.close < o) & (b.open > c))


@rule("candles")
def hammer_or_star(b: pd.DataFrame) -> pd.Series:
    body, span = (b.close - b.open).abs(), b.high - b.low
    top, bottom = np.maximum(b.open, b.close), np.minimum(b.open, b.close)
    small = (body > 0) & (body < span / 3)
    hammer = (bottom - b.low >= 2 * body) & (b.high - top <= 0.1 * span) & (b.low <= b.low.rolling(20).min())
    star = (b.high - top >= 2 * body) & (bottom - b.low <= 0.1 * span) & (b.high >= b.high.rolling(20).max())
    return sides(small & hammer, small & star)


def volatility_state(b: pd.DataFrame) -> tuple[str, float]:
    """Where the Bollinger BandWidth sits in its own year. Extremes tend to fade."""
    width = (4 * b.close.rolling(20).std(ddof=0) / b.close.rolling(20).mean()).iloc[-252:].dropna()
    rank = 100 * float((width <= width.iloc[-1]).mean()) if len(width) >= 200 else 50.0
    return ("narrow" if rank <= 10 else "wide" if rank >= 90 else "normal"), rank


def compute(b: pd.DataFrame) -> pd.DataFrame:
    """One column per rule. A day without enough history is NaN."""
    return pd.DataFrame({name: function(b) for rules in FAMILIES.values() for name, function in rules.items()})
