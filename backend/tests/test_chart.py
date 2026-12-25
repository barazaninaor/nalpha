from datetime import date

import numpy as np
import pytest

from nalpha import chain, chart
from tests.conftest import make_bars, wave


def load(closes):
    bars = make_bars(closes)
    return lambda names, *_: {names[0]: bars}


@pytest.fixture(autouse=True)
def fresh():
    chain._known.clear()
    yield
    chain._known.clear()


def test_the_picture_and_the_reading_follow_the_trend():
    rising = chart.chart("SPX", load(wave(1200, 0.0012)))
    assert len(rising["daily"]["candles"]) == 1200 == len(rising["daily"]["sma200"])
    assert 200 < len(rising["weekly"]["candles"]) < 260 and rising["weekly"]["sma50"][-1]
    assert rising["reading"]["lean"] > 0 and len(rising["reading"]["families"]) == 6
    chain._known.clear()
    falling = chart.chart("SPX", load(wave(1200, -0.0012)))
    assert falling["reading"]["lean"] < 0 and "bear" in falling["reading"]["verdict"]


def test_an_unfinished_week_is_left_out():
    bars = make_bars(np.linspace(100, 110, 23))
    last = bars.days[-1]
    done, open_week = chart.weekly(bars, date(2099, 1, 1)), chart.weekly(bars, last)
    assert len(open_week) == len(done) - (last.weekday() < 5)
    assert done.close[-1] == bars.close[-1] and done.volume.sum() == bars.volume.sum()
    assert done.high.max() == bars.high.max() and done.open[0] == bars.open[0]


def test_short_histories_and_failures():
    assert chart.chart("SPY", load(np.linspace(20, 30, 40)))["reading"] is None
    with pytest.raises(chain.NoOptions, match="candles"):
        chart.chart("QQQ", lambda *_: {})
    with pytest.raises(chain.NoOptions):
        chart.chart("NOPE")
