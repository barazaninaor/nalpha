"""Historical market for backtests: real prices and real IV, modelled option quotes.

Analysis sees candles up to yesterday; trades are priced at today's close and today's IV.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import date, timedelta
from math import log, sqrt
from typing import Any

import numpy as np

from nalpha.data.market import Bars, Events
from nalpha.domain import Quote
from nalpha.quant import black_scholes as bs


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def smile_iv(atm: float, spot: float, strike: float, t: float, model: dict[str, Any]) -> float:
    sd = log(strike / spot) / (atm * sqrt(max(t, 1 / 365)))
    slope = -model["put_skew"] * sd if sd < 0 else model["call_skew"] * sd
    return atm * min(max(1 + slope, 0.7), 1.8)


class SyntheticMarket:
    is_open = True

    def __init__(self, bars: dict[str, Bars], ivs: dict[str, dict[date, float]],
                 earnings: dict[str, list[date]], rate: float, model: dict[str, Any]) -> None:
        self._bars, self._ivs, self._earnings = bars, ivs, earnings
        self.rate, self._model = rate, model
        self._index = {s: {d: i for i, d in enumerate(b.days)} for s, b in bars.items()}
        self._iv_days = {s: sorted(series) for s, series in ivs.items()}
        self._iv_values = {s: np.array([ivs[s][d] for d in days]) for s, days in self._iv_days.items()}
        self.today = date.min

    def set_day(self, day: date) -> None:
        self.today = day
        self._quotes: dict[tuple[str, date], list[Quote]] = {}

    def bars(self, symbol: str) -> Bars | None:
        index = self._index.get(symbol, {}).get(self.today)
        return self._bars[symbol].upto(index) if index else None

    def spot(self, symbol: str) -> float | None:
        index = self._index.get(symbol, {}).get(self.today)
        return float(self._bars[symbol].close[index]) if index is not None else None

    def iv(self, symbol: str) -> float | None:
        return self._ivs.get(symbol, {}).get(self.today)

    def iv_history(self, symbol: str) -> np.ndarray:
        end = bisect_left(self._iv_days.get(symbol, []), self.today)
        return self._iv_values[symbol][max(0, end - 252):end] if end else np.array([])

    def events(self, symbol: str) -> Events:
        return Events(min((d for d in self._earnings.get(symbol, []) if d >= self.today), default=None))

    def dividends(self, symbol: str, after: date) -> float:
        return 0.0  # the adjusted prices already contain them

    def expirations(self, symbol: str) -> list[date]:
        months = [(self.today.year + (self.today.month - 1 + k) // 12, (self.today.month - 1 + k) % 12 + 1)
                  for k in range(6)]
        return [d for d in (third_friday(*m) for m in months) if d > self.today]

    def quote(self, symbol: str, right: str, strike: float, expiration: date) -> Quote | None:
        spot, atm = self.spot(symbol), self.iv(symbol)
        if spot is None or atm is None:
            return None
        t = max((expiration - self.today).days, 0) / 365
        iv = smile_iv(atm, spot, strike, t, self._model)
        mid = bs.price(right, spot, strike, t, iv, self.rate)
        half = max(self._model["half_spread_min"], mid * self._model["half_spread_pct"])
        return Quote(strike, right, expiration, max(mid - half, 0.0), mid + half, iv,
                     bs.delta(right, spot, strike, t, iv, self.rate))

    def quotes(self, symbol: str, expiration: date) -> list[Quote]:
        key = (symbol, expiration)
        if key not in self._quotes:
            spot, atm = self.spot(symbol), self.iv(symbol)
            result: list[Quote] = []
            if spot and atm:
                step = next(s for s in (0.5, 1, 2.5, 5, 10, 25, 50) if s >= spot * 0.008 or s == 50)
                reach = 2.6 * atm * sqrt(max((expiration - self.today).days, 1) / 365) * spot
                strikes = np.arange(np.ceil(max(spot - reach, step) / step) * step, spot + reach, step)
                result = [q for k in strikes for r in "CP" if (q := self.quote(symbol, r, float(k), expiration))
                          and q.bid > 0]
            self._quotes[key] = result
        return self._quotes[key]
