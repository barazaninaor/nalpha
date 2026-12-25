"""The Screener page: every optionable symbol with the numbers a person needs to choose a trade alone.

Two steps. `measure` takes a group of symbols on every GitHub run, so each is done about every hour. It runs in
market hours only, because option spreads mean nothing after the close. It covers candles, technical rules, option
liquidity, IV and dates. `refresh` is light and runs all day: it only brings new prices.
Prices come from Yahoo, about 15 minutes late, or from IBKR while live.py runs on the owner's computer.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nalpha.agents.technical import candles
from nalpha.config import screener_symbols, strategy
from nalpha.data.market import Bars
from nalpha.data.yahoo import YahooMarket
from nalpha.db import IvHistory, ScreenerRow
from nalpha.domain import Quote
from nalpha.quant import indicators, volatility

log = logging.getLogger(__name__)
NEW_YORK = ZoneInfo("America/New_York")
YAHOO_NAMES = {"SPX": "^SPX", "XSP": "^XSP"}
PRICE_EVERY = timedelta(minutes=14)
AT_ONCE = 120  # Yahoo refuses further requests after about 1,000 in a short time, and one symbol needs 2 to 4
OPTIONS_EVERY = timedelta(minutes=50)
IBKR_LASTS = timedelta(minutes=20)  # Yahoo does not replace a price from IBKR that is newer than this
YEAR = 252
# Best first: the typical bid-ask spread in percent, and the open contracts, that each number of bars needs.
SPREADS, INTEREST = (3, 6, 10, 20, 40), (50_000, 20_000, 5_000, 1_000, 200)


def yahoo_name(symbol: str) -> str:
    return YAHOO_NAMES.get(symbol, symbol)


def age(moment: datetime, now: datetime) -> timedelta:
    return now - moment.replace(tzinfo=moment.tzinfo or UTC)


def liquidity(quotes: list[Quote], spot: float) -> tuple[int, float] | None:
    """Zero to five bars, and the typical spread in percent, from options within 5% of the price."""
    near = [q for q in quotes if abs(q.strike - spot) <= 0.05 * spot]
    if len(near) < 4:
        return None
    spread = float(np.median([200 * (q.ask - q.bid) / (q.ask + q.bid) for q in near]))
    interest = sum(q.open_interest or 0 for q in quotes)
    by_spread = sum(spread <= limit for limit in SPREADS)
    return min(by_spread, sum(interest >= limit for limit in INTEREST)), round(spread, 1)


def technicals(bars: Bars) -> list[int]:
    """How many technical rules are bullish, neutral and bearish after the last completed candle."""
    last = indicators.compute(candles(bars)).iloc[-1].dropna()
    return [int((last > 0).sum()), int((last == 0).sum()), int((last < 0).sum())]


def change(closes: list[float], days: int) -> float | None:
    return round(100 * (closes[-1] / closes[-days - 1] - 1), 1) if len(closes) > days else None


def clean(value: Any) -> float | None:
    """A positive number, or None. IBKR sends NaN or -1 for a missing value."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def build_row(symbol: str, info: dict[str, Any], daily: dict[str, Any], quote: dict[str, Any]) -> dict[str, Any]:
    """What the page shows for one symbol: the daily measurements brought up to the newest price."""
    price, previous = clean(quote.get("price")), clean(quote.get("previous"))
    closes = list(daily.get("closes") or [])
    if price and closes:
        if quote.get("day") and quote["day"] > daily["last_day"]:
            closes.append(price)
        else:
            closes[-1] = price
    low, high = clean(quote.get("low52")), clean(quote.get("high52"))
    iv, ivs = clean(quote.get("iv")) or daily.get("iv"), daily.get("iv_range")
    position = None
    if price and low and high and high > low:
        position = round(100 * min(max((price - low) / (high - low), 0), 1))
    rsi = float(indicators.rsi(pd.Series(closes), 14).iloc[-1]) if len(closes) > 30 else math.nan
    recent = [volatility.realized_vol(np.array(closes), days) for days in (20, 60)]
    return {
        "symbol": symbol, "name": quote.get("name") or symbol, "group": info["group"], "kind": info["kind"],
        "bot": info["bot"], "last": price,
        "today_pct": round(100 * (price / previous - 1), 2) if price and previous else None,
        "month": [round(c, 2) for c in closes[-22:]],
        "liquidity": daily.get("liquidity"), "spread_pct": daily.get("spread_pct"), "beta": daily.get("beta"),
        "iv": round(100 * iv, 1) if iv else None,
        "iv_rank": round(volatility.iv_rank(np.array(ivs), iv)) if iv and ivs else None,
        "realized": round(50 * sum(recent), 1) if None not in recent else None,  # percent a year, like IV
        "rsi": round(rsi) if math.isfinite(rsi) else None, "techs": daily.get("techs"),
        "m3": change(closes, YEAR // 4), "m6": change(closes, YEAR // 2), "m12": change(closes, YEAR),
        "range52": position,
        "earnings": quote.get("earnings") or daily.get("earnings"), "ex_dividend": daily.get("ex_dividend"),
    }


def yahoo_quotes(symbols: list[str], now: datetime) -> dict[str, dict[str, Any]]:
    """Prices of all symbols in a few requests."""
    from yfinance.data import YfData

    names = {yahoo_name(s): s for s in symbols}
    today, result = now.astimezone(NEW_YORK).date(), {}
    for start in range(0, len(names), 100):
        reply = YfData().get("https://query1.finance.yahoo.com/v7/finance/quote",
                             params={"symbols": ",".join(list(names)[start:start + 100])})
        for q in reply.json()["quoteResponse"]["result"]:
            if q["symbol"] not in names:
                continue
            traded = q.get("regularMarketTime")
            earnings = q.get("earningsTimestampStart")
            earnings = datetime.fromtimestamp(earnings, NEW_YORK).date() if earnings else None
            result[names[q["symbol"]]] = {
                "price": q.get("regularMarketPrice"), "previous": q.get("regularMarketPreviousClose"),
                "low52": q.get("fiftyTwoWeekLow"), "high52": q.get("fiftyTwoWeekHigh"),
                "name": q.get("longName") or q.get("shortName"),
                "day": datetime.fromtimestamp(traded, NEW_YORK).date().isoformat() if traded else None,
                "earnings": earnings.isoformat() if earnings and earnings >= today else None}
    return result


def iv_ranges(db: Session, today: date, least_days: int) -> dict[str, list[float]]:
    """The lowest and highest IV of the past year, only for symbols with enough history for an IV Rank."""
    rows = db.execute(select(IvHistory.symbol, func.min(IvHistory.iv), func.max(IvHistory.iv))
                      .where(IvHistory.day >= today - timedelta(days=366), IvHistory.day < today)
                      .group_by(IvHistory.symbol).having(func.count() >= least_days))
    return {symbol: [low, high] for symbol, low, high in rows}


def save(db: Session, quotes: dict[str, dict[str, Any]], source: str, now: datetime) -> int:
    """Write new prices. A price from IBKR is kept while it is fresh."""
    infos, saved = screener_symbols(), 0
    for stored in db.scalars(select(ScreenerRow).where(ScreenerRow.symbol.in_(list(quotes)))):
        if source == "yahoo" and stored.source == "ibkr" and age(stored.priced_at, now) < IBKR_LASTS:
            continue
        if stored.symbol not in infos or not clean(quotes[stored.symbol].get("price")):
            continue
        # IBKR knows neither the name nor the earnings date, so those stay from the last Yahoo quote.
        known = {k: v for k, v in (stored.quote or {}).items() if k in ("name", "earnings", "low52", "high52")}
        stored.quote = known | {k: v for k, v in quotes[stored.symbol].items() if v is not None}
        stored.row = build_row(stored.symbol, infos[stored.symbol], stored.daily, stored.quote)
        stored.source, stored.priced_at = source, now
        saved += 1
    db.commit()
    return saved


def due(db: Session, now: datetime) -> bool:
    """In market hours, when the newest price is old. Until the first `measure` there is nothing to refresh."""
    local = now.astimezone(NEW_YORK)
    newest = db.scalar(select(func.max(ScreenerRow.priced_at)))
    if newest is None or local.weekday() > 4 or not time(9, 45) <= local.time() < time(16, 30):
        return False
    return age(newest, now) >= PRICE_EVERY


def refresh(db: Session, now: datetime) -> int:
    return save(db, yahoo_quotes(list(screener_symbols()), now), "yahoo", now)


def _options(market: YahooMarket, symbol: str) -> dict[str, Any]:
    """Whatever cannot be measured is left out, so the last good value stays."""
    name, found = yahoo_name(symbol), {}
    if iv := market.iv(name):
        found["iv"] = iv
    days = [d for d in market.expirations(name) if 20 <= (d - market.today).days <= 50]
    spot = market.spot(name)
    if days and spot:
        nearest = min(days, key=lambda d: abs((d - market.today).days - 30))
        if bars := liquidity(market.quotes(name, nearest), spot):
            found["liquidity"], found["spread_pct"] = bars
    return found


def measure(db: Session, now: datetime, symbols: Iterable[str] | None = None, limit: int = AT_ONCE) -> int:
    """Measure the symbols that waited longest. Returns how many were done.

    IV and liquidity change all day and are measured about every hour. Candles and dates need it once a day.
    """
    config, infos = strategy(), screener_symbols()
    today = now.astimezone(NEW_YORK).date()
    tried = {s: (day, at or "") for s, day, at in db.execute(select(
        ScreenerRow.symbol, ScreenerRow.measured_on, ScreenerRow.daily["options_at"].as_string()))}
    old = (now - OPTIONS_EVERY).isoformat()
    waiting = sorted((s for s in symbols or infos if tried.get(s, (None, ""))[1] < old),
                     key=lambda s: tried.get(s, (None, ""))[1])[:limit]
    if not waiting:
        return 0
    first_today = {s for s in waiting if tried.get(s, (None, ""))[0] != today}
    market = YahooMarket([yahoo_name(s) for s in waiting if s in first_today], {}, config["benchmark"],
                         config["pricing"]["risk_free_rate"], now)
    benchmark = market.bars(config["benchmark"])
    ranges = iv_ranges(db, today, config["screener"]["min_iv_history_days"])

    def one(symbol: str) -> tuple[str, dict[str, Any], dict[str, Any]]:
        base: dict[str, Any] = {"options_at": now.isoformat()}
        if symbol not in first_today:
            base |= _options(market, symbol)
            market.forget(yahoo_name(symbol))
            return symbol, base, {}
        bars = market.bars(yahoo_name(symbol))
        if bars is not None and benchmark is not None and len(bars) > 1:
            base |= {"closes": [round(float(c), 3) for c in bars.close[-YEAR - 10:]],
                     "last_day": bars.days[-1].isoformat(), "techs": technicals(bars),
                     "beta": round(volatility.beta(bars.close, benchmark.close), 2) if len(bars) > 60 else None}
        events = market.events(yahoo_name(symbol)) if infos[symbol]["kind"] == "stock" else None
        dates = {"earnings": events.earnings.isoformat() if events and events.earnings else None,
                 "ex_dividend": events.ex_dividend.isoformat() if events and events.ex_dividend else None}
        base |= _options(market, symbol)
        market.forget(yahoo_name(symbol))
        return symbol, base, dates

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(one, waiting))
    stored = {r.symbol: r for r in db.scalars(select(ScreenerRow))}
    for symbol, base, dates in results:
        row = stored.get(symbol)
        if row is None:
            row = ScreenerRow(symbol=symbol, daily={}, quote={}, row={}, source="yahoo")
            db.add(row)
        row.daily = row.daily | base | dates | {"iv_range": ranges.get(symbol)}
        if "closes" in base:  # otherwise the next run tries again
            row.measured_on = today
        if row.quote:
            row.row = build_row(symbol, infos[symbol], row.daily, row.quote)
        # The bot stores the IV of its own symbols. For the others a daily value keeps IV Rank current.
        if market.is_open and not infos[symbol]["bot"] and "iv" in base \
                and db.get(IvHistory, (symbol, today)) is None:
            db.add(IvHistory(symbol=symbol, day=today, iv=base["iv"], source="chain"))
    db.commit()
    return len(results)
