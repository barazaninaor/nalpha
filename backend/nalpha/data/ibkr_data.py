"""Read-only IV history from a local TWS. Never sends an order."""
from __future__ import annotations

import logging
import os
from datetime import date
from typing import Any

log = logging.getLogger(__name__)


def iv_history(ib: Any, contract: Any, duration: str = "5 Y", timeout: int = 30) -> dict[date, float]:
    bars = ib.reqHistoricalData(contract, "", duration, "1 day", "OPTION_IMPLIED_VOLATILITY", True,
                                timeout=timeout)
    return {bar.date: float(bar.close) for bar in bars if bar.close and bar.close > 0}


def fetch_iv_history(symbols: list[str], duration: str = "5 Y") -> dict[str, dict[date, float]]:
    from ib_async import IB, Stock  # local machine only, not installed on the server

    ib = IB()
    ib.connect(os.getenv("IB_HOST", "127.0.0.1"), int(os.getenv("IB_PORT", "7497")),
               clientId=int(os.getenv("IB_CLIENT_ID", "917")), readonly=True, timeout=15)
    try:
        result: dict[str, dict[date, float]] = {}
        for attempt in range(2):  # TWS slows down after a burst, and a slow request comes back empty
            for symbol in [s for s in symbols if not result.get(s)]:
                contract = Stock(symbol, "SMART", "USD")
                ib.qualifyContracts(contract)
                result[symbol] = iv_history(ib, contract, duration, 30 * (attempt + 1))
                log.info("%s: %d days", symbol, len(result[symbol]))
        return result
    finally:
        ib.disconnect()
