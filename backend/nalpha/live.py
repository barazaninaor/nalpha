"""Connects the site with TWS while it is open on the owner's computer.

This connection only reads. Orders that the owner approved on the site go through `nalpha.orders`.

It waits for TWS, sends the account and the quotes that the Calculator asks for (see `nalpha.feed`), and loads
missing IV history, which is what IV Rank needs. If the login has live prices, it also
brings prices and IV for every symbol every 15 minutes. When TWS closes, it waits again,
and the cloud goes back to Yahoo prices.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from nalpha import feed, orders, screen
from nalpha.config import screener_symbols, strategy
from nalpha.data.ibkr_data import iv_history
from nalpha.db import IvHistory, ScreenerRow, session
from nalpha.service import store_iv

log = logging.getLogger(__name__)
EVERY = 900      # seconds between updates
RETRY = 60       # seconds between attempts to find TWS
AT_ONCE = 40     # TWS allows 100 streaming symbols, and the owner's own open windows count too
ASK = 3          # seconds between looks for a question from the Calculator
ACCOUNT = 30     # seconds between account updates
SETTLE = 15      # the most seconds to wait for the prices of one group
TICKS = "106,165"  # implied volatility and the 52-week range. Only accounts with live data receive them


def contract(symbol: str) -> Any:
    from ib_async import Index, Stock
    index = screener_symbols()[symbol]["kind"] == "index"
    return Index(symbol, "CBOE", "USD") if index else Stock(symbol, "SMART", "USD")


def session_day(now: datetime) -> date:
    """The trading day that the newest price belongs to: before the open and on weekends, the one before."""
    local = now.astimezone(screen.NEW_YORK)
    day = local.date() if local.time() >= dt.time(9, 30) else local.date() - timedelta(days=1)
    return day - timedelta(days=max(day.weekday() - 4, 0))


def has_live_prices(ib: Any, contract: Any) -> bool:
    """Asks for one symbol only. Without a data subscription, or with the same user logged in elsewhere, the answer
    is no. Late IBKR prices are no better than Yahoo's, and TWS warns the owner when many of them are requested."""
    ib.reqMarketDataType(1)
    ticker = ib.reqMktData(contract, "", False, False)
    for _ in range(SETTLE):
        ib.sleep(1)
        if screen.clean(ticker.last):
            break
    live = bool(screen.clean(ticker.last)) and ticker.marketDataType == 1
    ib.cancelMktData(contract)
    return live


def read_quotes(ib: Any, contracts: dict[str, Any], day: date) -> dict[str, dict[str, Any]]:
    """Live prices of all symbols, in small groups."""
    found: dict[str, dict[str, Any]] = {}
    names = list(contracts)
    for start in range(0, len(names), AT_ONCE):
        group = {s: ib.reqMktData(contracts[s], TICKS, False, False) for s in names[start:start + AT_ONCE]}
        for _ in range(SETTLE):
            ib.sleep(1)
            if all(screen.clean(t.last) for t in group.values()):
                break
        for symbol, ticker in group.items():
            if ticker.marketDataType == 1 and (price := screen.clean(ticker.last)):
                found[symbol] = {"price": price, "previous": screen.clean(ticker.close), "day": day.isoformat(),
                                 "iv": screen.clean(ticker.impliedVolatility),
                                 "low52": screen.clean(ticker.low52week),
                                 "high52": screen.clean(ticker.high52week)}
            ib.cancelMktData(contracts[symbol])
        ib.sleep(2)  # TWS frees the lines a moment later
    return found


def missing_history(today: date) -> list[str]:
    """Symbols without enough IV history for an IV Rank."""
    least = strategy()["screener"]["min_iv_history_days"]
    with session() as db:
        enough = set(db.scalars(select(IvHistory.symbol).where(IvHistory.day >= today - timedelta(days=366))
                                .group_by(IvHistory.symbol).having(func.count() >= least)))
    return [s for s in screener_symbols() if s not in enough]


def load_history(ib: Any, contracts: dict[str, Any], today: date, until: float,
                 tried: set[str], between: Callable[[], None] = lambda: None) -> int:
    """Loads history until it is time for the next prices. The rest waits for the next round."""
    loaded, least = 0, strategy()["screener"]["min_iv_history_days"]
    for symbol in [s for s in missing_history(today) if s not in tried]:
        if time.monotonic() > until:
            break
        between()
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


def session_with_tws(ib: Any, trader: orders.Trader) -> None:
    """Everything that happens from connecting until TWS closes."""
    contracts = {s: contract(s) for s in screener_symbols()}
    ib.qualifyContracts(*contracts.values())
    contracts = {s: c for s, c in contracts.items() if c.conId}
    tried: set[str] = set()
    looked = shown = -float("inf")

    def answer() -> None:
        nonlocal looked, shown
        if (clock := time.monotonic()) - looked >= ASK:
            looked, with_account = clock, clock - shown >= ACCOUNT
            shown = clock if with_account else shown
            feed.serve(ib, datetime.now(UTC), with_account)
            if trader.work():
                shown = -float("inf")  # an order was filled, so read the account and the fills right away

    answer()
    while ib.isConnected():
        started, now = time.monotonic(), datetime.now(UTC)
        today = now.astimezone(screen.NEW_YORK).date()
        if has_live_prices(ib, contracts[strategy()["benchmark"]]):
            quotes = read_quotes(ib, contracts, session_day(now))
            with session() as db:
                saved = screen.save(db, quotes, "ibkr", now)
            log.info("%s: %d live prices", now.astimezone().strftime("%H:%M"), saved)
        else:
            log.info("%s: this IBKR login has no live prices (no data subscription, or logged in elsewhere). "
                     "The Screener keeps Yahoo prices", now.astimezone().strftime("%H:%M"))
        if loaded := load_history(ib, contracts, today, started + EVERY - 60, tried, answer):
            log.info("IV history loaded for %d symbols", loaded)
        while ib.isConnected() and time.monotonic() < started + EVERY:
            answer()
            ib.sleep(1)


def run() -> None:
    from ib_async import IB
    logging.getLogger("ib_async").setLevel(logging.CRITICAL)
    host, port = os.getenv("IB_HOST") or "127.0.0.1", int(os.getenv("IB_PORT") or 7497)
    client = int(os.getenv("IB_CLIENT_ID") or 917) + 1  # its own number, so other nalpha commands can also connect
    waiting = False
    while True:
        ib, trader = IB(), orders.Trader(host, port, client + 1)
        try:
            ib.connect(host, port, clientId=client, readonly=True, timeout=10)
            log.info("Connected to TWS, read-only")
            waiting = False
            session_with_tws(ib, trader)
        except (OSError, TimeoutError):
            if not waiting:
                log.info("Waiting for TWS on port %d. Leave this window open", port)
            waiting = True
        except Exception as error:  # a lost connection in the middle of a request, or the database
            log.warning("Stopped (%s), trying again in a minute", type(error).__name__)
        finally:
            trader.close()
            ib.disconnect()
        time.sleep(RETRY)
