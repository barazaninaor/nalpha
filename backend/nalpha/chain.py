"""Real option quotes for the Calculator page, from Yahoo and about 15 minutes late."""
from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import yfinance as yf

from nalpha.config import screener_symbols, strategy
from nalpha.data.yahoo import NEW_YORK, clean_quotes
from nalpha.screen import yahoo_name

KEEP = 300  # seconds: repeated visits do not ask Yahoo again
AROUND = 0.35  # strikes further than this from the price are left out
PROBLEM = "Yahoo did not send option prices. Type the prices yourself or try again"
_known: dict[tuple[str, ...], tuple[float, Any]] = {}


class NoOptions(Exception):
    pass


def remember(key: tuple[str, ...], ask: Callable[[], Any], problem: str = PROBLEM) -> Any:
    now = time.monotonic()
    for old in [k for k, (at, _) in list(_known.items()) if now - at > KEEP]:
        _known.pop(old, None)
    if key not in _known:
        try:
            _known[key] = (now, ask())
        except Exception as error:  # yfinance raises many unrelated types
            raise NoOptions(problem) from error
    return _known[key][1]


def expirations(symbol: str) -> list[str]:
    if symbol not in screener_symbols():
        raise NoOptions("This symbol is not in the Screener")

    def ask() -> list[str]:
        if not (found := list(yf.Ticker(yahoo_name(symbol)).options)):
            raise LookupError("no expirations")  # sometimes Yahoo sends nothing. Do not remember it
        return found
    return remember((symbol,), ask)


def board(symbol: str, expiration: date) -> dict[str, Any]:
    """Two-sided quotes of one expiration: right, strike, bid, ask, IV."""
    if expiration.isoformat() not in expirations(symbol):
        raise NoOptions("No options expire on this day")

    def ask() -> dict[str, Any]:
        chain = yf.Ticker(yahoo_name(symbol)).option_chain(expiration.isoformat())
        spot = float(chain.underlying["regularMarketPrice"])
        today, rate = datetime.now(UTC).astimezone(NEW_YORK).date(), strategy()["pricing"]["risk_free_rate"]
        quotes = [q for right, frame in (("C", chain.calls), ("P", chain.puts))
                  for q in clean_quotes(frame, right, expiration, spot, today, rate)]
        return {"spot": spot, "open": chain.underlying.get("marketState") == "REGULAR",
                "quotes": [[q.right, q.strike, q.bid, q.ask, round(q.iv, 4)] for q in quotes
                           if abs(q.strike / spot - 1) <= AROUND]}
    return remember((symbol, expiration.isoformat()), ask)
