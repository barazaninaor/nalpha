"""Shared fixtures. No test uses the network, TWS or the real database."""
from datetime import date, timedelta

import numpy as np
import pytest

from nalpha.backtest import first_method
from nalpha.config import strategy
from nalpha.data.market import Bars
from nalpha.data.synthetic import SyntheticMarket


def make_bars(closes, volumes=None, end=date(2026, 6, 12)) -> Bars:
    closes = np.asarray(closes, dtype=float)
    days, day = [], end
    while len(days) < len(closes):
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    volumes = np.full(len(closes), 5e6) if volumes is None else np.asarray(volumes, dtype=float)
    return Bars(np.array(days[::-1]), opens, np.maximum(opens, closes) * 1.003, np.minimum(opens, closes) * 0.997,
                closes, volumes)


def wave(n=520, drift=0.0, size=0.02, start=100.0):
    """A path with a trend and regular swings, so that swing points exist."""
    x = np.arange(n)
    return start * np.exp(drift * x + size * np.sin(x / 5))


@pytest.fixture
def config():
    """The first method, which uses every structure, so every path is tested."""
    return first_method(strategy())


@pytest.fixture
def make_market(config):
    """Market with chosen price paths and a flat IV history that ends at `iv_now`."""
    def build(paths, iv_now=0.30, iv_low=0.15, iv_high=0.32, earnings=None):
        bars = {s: make_bars(p) for s, p in paths.items()}
        ivs = {}
        for symbol, b in bars.items():
            series = dict(zip(b.days, np.linspace(iv_low, iv_high, len(b.days)), strict=True))
            series[b.days[-1]] = iv_now
            ivs[symbol] = series
        market = SyntheticMarket(bars, ivs, earnings or {}, 0.04, config["backtest_model"])
        market.set_day(date(2026, 6, 12))
        return market
    return build
