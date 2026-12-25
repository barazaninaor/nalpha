"""Live market from Yahoo Finance. Any failure returns "no data" for that symbol, never a guess."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from nalpha.data.market import Bars, Events
from nalpha.domain import Quote
from nalpha.quant import black_scholes as bs

log = logging.getLogger(__name__)
NEW_YORK = ZoneInfo("America/New_York")
FIELDS = ("Open", "High", "Low", "Close", "Volume")


def download_bars(symbols: list[str], period: str, before: date) -> dict[str, Bars]:
    """Split- and dividend-adjusted completed candles strictly before `before`."""
    raw = yf.download(symbols, period=period, auto_adjust=True, progress=False, group_by="ticker", threads=4)
    result: dict[str, Bars] = {}
    for symbol in symbols:
        try:
            frame = raw[symbol][list(FIELDS)].dropna()
        except KeyError:
            continue
        frame = frame[pd.DatetimeIndex(frame.index).date < before]
        if len(frame):
            days = np.array(pd.DatetimeIndex(frame.index).date)
            result[symbol] = Bars(days, *(frame[f].to_numpy(dtype=float) for f in FIELDS))
    return result


def clean_quotes(frame: pd.DataFrame, right: str, expiration: date, spot: float, today: date,
                 rate: float) -> list[Quote]:
    """Keep two-sided quotes and solve IV from the mid price."""
    t = max((expiration - today).days, 0.5) / 365
    quotes = []
    for row in frame.itertuples():
        bid, ask, strike = float(row.bid or 0), float(row.ask or 0), float(row.strike)
        if not (0 < bid <= ask):
            continue
        iv = bs.implied_vol(right, (bid + ask) / 2, spot, strike, t, rate)
        if iv is None:
            continue
        interest = getattr(row, "openInterest", None)
        quotes.append(Quote(strike, right, expiration, bid, ask, iv,
                            bs.delta(right, spot, strike, t, iv, rate),
                            None if interest is None or pd.isna(interest) else int(interest)))
    return quotes


class YahooMarket:
    def __init__(self, symbols: list[str], iv_histories: dict[str, np.ndarray], benchmark: str,
                 rate: float, now: datetime | None = None) -> None:
        moment = (now or datetime.now(UTC)).astimezone(NEW_YORK)
        self.today = moment.date()
        self.rate = rate
        self._iv_histories = iv_histories
        self._bars = download_bars(sorted({*symbols, benchmark}), "2y", self.today)
        self._chains: dict[tuple[str, date], list[Quote]] = {}
        self._raw: dict[tuple[str, str, float, date], tuple[float, float]] = {}
        self._expirations: dict[str, list[date]] = {}
        self._spots: dict[str, float | None] = {}
        self._states: dict[str, str] = {}
        self._iv: dict[str, float | None] = {}
        self.spot(benchmark)
        self.is_open = self._states.get(benchmark) == "REGULAR"

    def bars(self, symbol: str) -> Bars | None:
        return self._bars.get(symbol)

    def spot(self, symbol: str) -> float | None:
        if symbol not in self._spots:
            self._spots[symbol] = None
            near = [d for d in self.expirations(symbol) if d > self.today + timedelta(days=20)]
            if near:
                self.quotes(symbol, near[0])
        return self._spots[symbol]

    def expirations(self, symbol: str) -> list[date]:
        if symbol not in self._expirations:
            try:
                self._expirations[symbol] = [date.fromisoformat(d) for d in yf.Ticker(symbol).options]
            except Exception as error:  # yfinance raises many unrelated types
                log.warning("%s: no expirations (%s)", symbol, type(error).__name__)
                self._expirations[symbol] = []
        return self._expirations[symbol]

    def quotes(self, symbol: str, expiration: date) -> list[Quote]:
        key = (symbol, expiration)
        if key not in self._chains:
            self._chains[key] = []
            try:
                chain = yf.Ticker(symbol).option_chain(expiration.isoformat())
                spot = float(chain.underlying["regularMarketPrice"])
                self._spots[symbol] = spot
                self._states[symbol] = str(chain.underlying.get("marketState"))
                for right, frame in (("C", chain.calls), ("P", chain.puts)):
                    for row in frame.itertuples():
                        if row.ask and row.ask > 0 and row.ask >= (row.bid or 0):
                            self._raw[symbol, right, float(row.strike), expiration] = (
                                float(row.bid or 0), float(row.ask))
                self._chains[key] = [
                    *clean_quotes(chain.calls, "C", expiration, spot, self.today, self.rate),
                    *clean_quotes(chain.puts, "P", expiration, spot, self.today, self.rate)]
            except Exception as error:
                log.warning("%s %s: no chain (%s)", symbol, expiration, type(error).__name__)
        return self._chains[key]

    def forget(self, symbol: str) -> None:
        """Free the option chains of a finished symbol, which take most of the memory."""
        self._chains = {k: v for k, v in list(self._chains.items()) if k[0] != symbol}
        self._raw = {k: v for k, v in list(self._raw.items()) if k[0] != symbol}

    def quote(self, symbol: str, right: str, strike: float, expiration: date) -> Quote | None:
        """One contract, including zero-bid ones, which a nearly worthless short leg often is."""
        quotes, spot = self.quotes(symbol, expiration), self.spot(symbol)
        found = next((q for q in quotes if q.right == right and q.strike == strike), None)
        raw = self._raw.get((symbol, right, strike, expiration))
        if found or raw is None or spot is None:
            return found
        iv = self.iv(symbol) or 0.0
        t = max((expiration - self.today).days, 0.5) / 365
        return Quote(strike, right, expiration, *raw, iv, bs.delta(right, spot, strike, t, iv, self.rate))

    def iv(self, symbol: str) -> float | None:
        """At-the-money IV of the expiration nearest 30 days: call and put averaged."""
        if symbol not in self._iv:
            self._iv[symbol] = None
            candidates = [d for d in self.expirations(symbol) if 20 <= (d - self.today).days <= 50]
            if candidates:
                expiration = min(candidates, key=lambda d: abs((d - self.today).days - 30))
                quotes, spot = self.quotes(symbol, expiration), self.spot(symbol)
                sides = []
                for right in "CP":
                    side = [q for q in quotes if q.right == right]
                    if side and spot:
                        nearest = min(side, key=lambda q: abs(q.strike - spot))
                        if abs(nearest.strike / spot - 1) < 0.03:
                            sides.append(nearest.iv)
                if len(sides) == 2:
                    self._iv[symbol] = sum(sides) / 2
        return self._iv[symbol]

    def iv_history(self, symbol: str) -> np.ndarray:
        return self._iv_histories.get(symbol, np.array([]))

    def dividends(self, symbol: str, after: date) -> float | None:
        """Dollars per share with an ex-date after `after`, up to today."""
        try:
            paid = yf.Ticker(symbol).dividends
        except Exception as error:
            log.warning("%s: no dividends (%s)", symbol, type(error).__name__)
            return None
        return float(sum(v for d, v in paid.items() if after < d.date() <= self.today))

    def events(self, symbol: str) -> Events:
        try:
            calendar = yf.Ticker(symbol).calendar or {}
        except Exception as error:
            log.warning("%s: no calendar (%s)", symbol, type(error).__name__)
            return Events()
        upcoming = [d for d in calendar.get("Earnings Date") or [] if d >= self.today]
        ex_dividend = calendar.get("Ex-Dividend Date")
        return Events(min(upcoming, default=None),
                      ex_dividend if ex_dividend and ex_dividend >= self.today else None)
