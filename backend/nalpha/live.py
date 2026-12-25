"""Feeds the Screener from TWS while it is open on the owner's computer. Read-only: it can never send an order.

It waits for TWS, brings prices and IV for every symbol every 15 minutes, and loads missing IV history in between,
which is what IV Rank needs. When TWS closes, it waits again, and the cloud goes back to Yahoo prices.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from nalpha import screen
from nalpha.config import screener_symbols, strategy
from nalpha.data.ibkr_data import iv_history
from nalpha.db import IvHistory, ScreenerRow, session
from nalpha.service import store_iv

log = logging.getLogger(__name__)
EVERY = 900      # seconds between updates
RETRY = 60       # seconds between attempts to find TWS
AT_ONCE = 90     # TWS allows 100 streaming symbols
SETTLE = 15      # the most seconds to wait for the prices of one group
TICKS = "106,165"  # implied volatility and the 52-week range. Only accounts with live data receive them
COMPETING = 10197  # TWS error: the same user is logged in to live trading elsewhere, which takes the prices


def contract(symbol: str) -> Any:
    from ib_async import Index, Stock
    index = screener_symbols()[symbol]["kind"] == "index"
    return Index(symbol, "CBOE", "USD") if index else Stock(symbol, "SMART", "USD")


def session_day(now: datetime) -> date:
    """The trading day that the newest price belongs to: before the open and on weekends, the one before."""
    local = now.astimezone(screen.NEW_YORK)
    day = local.date() if local.time() >= dt.time(9, 30) else local.date() - timedelta(days=1)
    return day - timedelta(days=max(day.weekday() - 4, 0))


def read_quotes(ib: Any, contracts: dict[str, Any], day: date) -> tuple[dict[str, dict[str, Any]], bool]:
    """Prices of all symbols, and whether they are really live. Without a data subscription they are late."""
    ib.reqMarketDataType(3)  # live where the account has it, otherwise 15 minutes late
    found: dict[str, dict[str, Any]] = {}
    kinds = []
    names = list(contracts)
    for start in range(0, len(names), AT_ONCE):
        group = {s: ib.reqMktData(contracts[s], TICKS, False, False) for s in names[start:start + AT_ONCE]}
        for _ in range(SETTLE):
            ib.sleep(1)
            if all(screen.clean(t.last) for t in group.values()):
                break
        for symbol, ticker in group.items():
            if price := screen.clean(ticker.last) or screen.clean(ticker.marketPrice()):
                found[symbol] = {"price": price, "previous": screen.clean(ticker.close), "day": day.isoformat(),
                                 "iv": screen.clean(ticker.impliedVolatility),
                                 "low52": screen.clean(ticker.low52week),
                                 "high52": screen.clean(ticker.high52week)}
                kinds.append(ticker.marketDataType)
            ib.cancelMktData(contracts[symbol])
    return found, bool(kinds) and kinds.count(1) > len(kinds) / 2


def missing_history(today: date) -> list[str]:
    """Symbols without enough IV history for an IV Rank."""
    least = strategy()["screener"]["min_iv_history_days"]
    with session() as db:
        enough = set(db.scalars(select(IvHistory.symbol).where(IvHistory.day >= today - timedelta(days=366))
                                .group_by(IvHistory.symbol).having(func.count() >= least)))
    return [s for s in screener_symbols() if s not in enough]


def load_history(ib: Any, contracts: dict[str, Any], today: date, until: float,
                 tried: set[str]) -> int:
    """Loads history until it is time for the next prices. The rest waits for the next round."""
    loaded, least = 0, strategy()["screener"]["min_iv_history_days"]
    for symbol in [s for s in missing_history(today) if s not in tried]:
        if time.monotonic() > until:
            break
        tried.add(symbol)  # a young company never has enough, so ask once
        if symbol in contracts and (values := iv_history(ib, contracts[symbol])):
            with session() as db:
                store_iv(db, {symbol: values}, "ibkr")
                year = [iv for day, iv in values.items() if today - timedelta(days=366) <= day < today]
                if (stored := db.get(ScreenerRow, symbol)) and len(year) >= least:
                    stored.daily = stored.daily | {"iv": values[max(values)], "iv_range": [min(year), max(year)]}
                    stored.row = screen.build_row(symbol, screener_symbols()[symbol], stored.daily, stored.quote)
                db.commit()
            loaded += 1
    return loaded


def session_with_tws(ib: Any) -> None:
    """Everything that happens from connecting until TWS closes."""
    contracts = {s: contract(s) for s in screener_symbols()}
    ib.qualifyContracts(*contracts.values())
    contracts = {s: c for s, c in contracts.items() if c.conId}
    tried: set[str] = set()
    refused: set[str] = set()
    ib.errorEvent += lambda _, code, message, about: refused.add(getattr(about, "symbol", "")) \
        if code == COMPETING else None
    while ib.isConnected():
        refused.clear()
        started, now = time.monotonic(), datetime.now(UTC)
        today = now.astimezone(screen.NEW_YORK).date()
        quotes, real_time = read_quotes(ib, contracts, session_day(now))
        with session() as db:
            saved = screen.save(db, quotes, "ibkr" if real_time else "ibkr_late", now)
        log.info("%s: %d symbols updated, %s prices", now.astimezone().strftime("%H:%M"), saved,
                 "live" if real_time else "15-minute late")
        if refused:
            log.info("No price for %d symbols, because this user is also logged in to IBKR elsewhere. "
                     "Yahoo prices stay for them", len(refused))
        if loaded := load_history(ib, contracts, today, started + EVERY - 60, tried):
            log.info("IV history loaded for %d symbols", loaded)
        while ib.isConnected() and time.monotonic() < started + EVERY:
            ib.sleep(1)


def run() -> None:
    from ib_async import IB
    logging.getLogger("ib_async").setLevel(logging.CRITICAL)
    host, port = os.getenv("IB_HOST") or "127.0.0.1", int(os.getenv("IB_PORT") or 7497)
    client = int(os.getenv("IB_CLIENT_ID") or 917) + 1  # its own number, so other nalpha commands can also connect
    waiting = False
    while True:
        ib = IB()
        try:
            ib.connect(host, port, clientId=client, readonly=True, timeout=10)
            log.info("Connected to TWS, read-only")
            waiting = False
            session_with_tws(ib)
        except (OSError, TimeoutError):
            if not waiting:
                log.info("Waiting for TWS on port %d. Leave this window open", port)
            waiting = True
        except Exception as error:  # a lost connection in the middle of a request, or the database
            log.warning("Stopped (%s), trying again in a minute", type(error).__name__)
        finally:
            ib.disconnect()
        time.sleep(RETRY)
