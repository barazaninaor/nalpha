"""The view of the market that agents receive. Live and backtest implement the same interface."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import numpy as np

from nalpha.domain import Quote


@dataclass(frozen=True)
class Bars:
    """Completed daily candles, oldest first."""
    days: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray

    def __len__(self) -> int:
        return len(self.close)

    def upto(self, end: int) -> Bars:
        start = max(0, end - 520)
        return Bars(*(getattr(self, f)[start:end] for f in ("days", "open", "high", "low", "close", "volume")))


@dataclass(frozen=True)
class Events:
    earnings: date | None = None
    ex_dividend: date | None = None


class Market(Protocol):
    today: date
    rate: float
    is_open: bool

    def bars(self, symbol: str) -> Bars | None: ...
    def spot(self, symbol: str) -> float | None: ...
    def iv(self, symbol: str) -> float | None: ...
    def iv_history(self, symbol: str) -> np.ndarray: ...
    def events(self, symbol: str) -> Events: ...
    def dividends(self, symbol: str, after: date) -> float | None: ...
    def expirations(self, symbol: str) -> list[date]: ...
    def quotes(self, symbol: str, expiration: date) -> list[Quote]: ...
    def quote(self, symbol: str, right: str, strike: float, expiration: date) -> Quote | None: ...
