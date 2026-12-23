"""Measures how actively a symbol's options trade. Used to choose the universe, not on every run."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import yfinance as yf


def measure(symbol: str, today: date) -> dict[str, Any] | None:
    """Contracts traded in the last session up to 60 days out, and the bid-ask spread near 30-45 days."""
    try:
        ticker = yf.Ticker(symbol)
        dates = {d: (date.fromisoformat(d) - today).days for d in ticker.options}
        near = [d for d, days in dates.items() if 0 <= days <= 60]
        if not near:
            return None
        chains = {d: ticker.option_chain(d) for d in near}
        volume = sum(float(side.volume.fillna(0).sum()) for c in chains.values() for side in (c.calls, c.puts))
        chosen = min(near, key=lambda d: abs(dates[d] - 35))
        spot = float(chains[chosen].underlying["regularMarketPrice"])
        spreads = []
        for side, low, high in ((chains[chosen].puts, 0.90, 1.0), (chains[chosen].calls, 1.0, 1.10)):
            rows = side[(side.strike / spot).between(low, high) & (side.bid > 0) & (side.ask >= side.bid)]
            spreads += list((rows.ask - rows.bid) / ((rows.ask + rows.bid) / 2))
        spreads.sort()
        return {"symbol": symbol, "price": round(spot, 2), "option_volume": round(volume),
                "spread_pct": round(100 * spreads[len(spreads) // 2], 1) if spreads else None}
    except Exception:  # a symbol that cannot be measured is not chosen
        return None


def measure_all(symbols: list[str], today: date, workers: int = 8) -> list[dict[str, Any]]:
    with ThreadPoolExecutor(workers) as pool:
        found = [m for m in pool.map(lambda s: measure(s, today), symbols) if m]
    return sorted(found, key=lambda m: -m["option_volume"])
