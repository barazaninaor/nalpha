import numpy as np
import pytest

from nalpha.agents.analyst import Analyst
from nalpha.agents.technical import ChartReader, TechnicalAnalyst, candles, swing_points
from nalpha.quant import indicators
from tests.conftest import make_bars, wave


def view(config, bars, beta=1.0):
    technical, signals = TechnicalAnalyst(config).review("X", bars)
    return Analyst(config).review("X", technical.details, signals, beta), signals, technical


def test_uptrend_is_bullish_and_downtrend_bearish(config):
    assert view(config, make_bars(wave(drift=0.002)))[0].verdict == "bullish"
    assert view(config, make_bars(wave(drift=-0.002)))[0].verdict == "bearish"


def test_sideways_is_neutral(config):
    x = np.arange(520)
    report = view(config, make_bars(100 + 3 * np.sin(x / 5)))[0]
    assert abs(report.score) < 60


def test_mirrored_prices_give_mirrored_core_signals(config):
    up, down = (view(config, make_bars(wave(drift=d)))[1] for d in (0.002, -0.002))
    for name in ("trend_structure", "weekly_trend"):
        assert up[name].value == -down[name].value == 1


def test_equal_highs_are_one_swing_point():
    values = np.array([1, 2, 3, 4, 5, 9, 9, 5, 4, 3, 2, 1, 1.0])
    assert list(swing_points(values, 5, True)) == [5]


def breakout_path(jump):
    x = np.arange(520)
    closes = 100 + 3 * np.sin(x / 5)
    closes[-3:] = [103, 104, 100 + jump]
    return closes


def test_breakout_needs_volume(config):
    quiet, loud = np.full(520, 5e6), np.full(520, 5e6)
    loud[-3:] = 15e6
    weak = view(config, make_bars(breakout_path(9), quiet))[1]["breakout"]
    strong = view(config, make_bars(breakout_path(9), loud))[1]["breakout"]
    assert 0 < weak.value < strong.value
    assert "heavy volume" in strong.note


def test_gap_with_trend_counts_more_than_against(config):
    for drift, expected in ((0.002, 1.0), (-0.002, 0.3)):
        bars = make_bars(wave(drift=drift, size=0.03))
        i = -3
        bars.open[i] = bars.close[i - 1] * 1.08
        bars.close[i:] = bars.open[i] * 1.01
        bars.open[i + 1:] = bars.close[i]
        bars.high[i:], bars.low[i:] = bars.close[i:] * 1.002, bars.open[i] * 0.999
        assert view(config, bars)[1]["gap"].value == pytest.approx(expected)


def test_climax_at_the_high_is_bearish(config):
    bars = make_bars(wave(drift=0.002))
    bars.volume[-2] = 9e7
    top, close = bars.high.max() * 1.1, bars.close[-2]
    bars.high[-2], bars.low[-2], bars.close[-2] = top, close * 0.97, close * 0.98
    assert view(config, bars)[1]["climax"].value == -1


def test_wild_stock_is_speculative(config):
    rng = np.random.default_rng(3)
    closes = 50 * np.exp(np.cumsum(rng.normal(0, 0.07, 520)))
    assert view(config, make_bars(closes), beta=2.5)[0].details["identity"] == "speculative"


def test_analysis_ignores_older_history(config):
    """Only the trailing window matters, so a backtest slice equals the live download."""
    bars = make_bars(wave(n=900, drift=0.001))
    a = TechnicalAnalyst(config).review("X", bars.upto(900))[0].details
    b = TechnicalAnalyst(config).review("X", bars)[0].details
    assert a == b


def test_chart_rules_only_look_backwards():
    rng = np.random.default_rng(3)
    bars = make_bars(100 * np.exp(np.cumsum(rng.normal(0, 0.015, 500))), rng.uniform(1e6, 3e6, 500))
    table = candles(bars)
    whole, cut = indicators.compute(table), indicators.compute(table.iloc[:400])
    assert whole.shape[1] == sum(len(f) for f in indicators.FAMILIES.values()) == 26
    np.testing.assert_allclose(whole.iloc[:400].to_numpy(dtype=float), cut.to_numpy(dtype=float), atol=1e-9)
    assert whole.abs().max().max() <= 1 + 1e-9 and not whole.iloc[-1].isna().any()


def test_chart_rules_read_a_trend_and_are_only_reported(config):
    up, down = (make_bars(wave(drift=d)) for d in (0.002, -0.002))
    families = [TechnicalAnalyst(config).review("X", b)[0].details["charts"]["families"] for b in (up, down)]
    assert families[0]["trend"] > 0.5 and families[1]["trend"] < -0.5
    silent = {**config, "technical": {**config["technical"], "chart_rules": False}}
    assert TechnicalAnalyst(silent).review("X", up)[1] == TechnicalAnalyst(config).review("X", up)[1]


def test_timing_needs_the_trend():
    trend = dict.fromkeys(indicators.FAMILIES["trend"], 1.0)
    rising = trend | dict.fromkeys(indicators.FAMILIES["momentum"], 1.0)
    assert ChartReader.confirms(1, "agree", rising) and not ChartReader.confirms(-1, "agree", rising)
    assert ChartReader.confirms(1, "dip", trend | {"rsi_2": 1.0}) and not ChartReader.confirms(1, "dip", trend)
