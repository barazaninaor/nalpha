"""Live trial of the filtered 1:45pm Sandwich: one contract a day with virtual money, on real quotes.

It has its own record and never touches the portfolio, its cash or a broker, so the two can be judged apart.
The rules are the ones backtested in bots.py. The first complete look at the market decides the day.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import Any, Protocol

import pandas as pd
import yfinance as yf
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nalpha import bots
from nalpha.broker.fills import net_cash
from nalpha.config import strategy
from nalpha.db import TrialTrade, utcnow
from nalpha.domain import MULTIPLIER, Quote
from nalpha.quant import black_scholes as bs
from nalpha.service import system_state

log = logging.getLogger(__name__)
# Free quotes are 15 minutes old, so 2:00pm shows the market of 1:45pm.
FIRST_LOOK, LAST_LOOK, SETTLE_FROM = time(14), time(14, 30), time(16, 30)
OLDEST_QUOTE = timedelta(minutes=30)


@dataclass
class Look:
    """What the market showed at one moment."""
    spot: float
    vix: float
    closes: list[float]  # S&P 500, completed days only
    quotes: dict[tuple[str, float], Quote]


class Source(Protocol):
    def look(self, now: datetime) -> Look | None: ...
    def close(self, day: date) -> float | None: ...


def implied_spot(quotes: dict[tuple[str, float], Quote], near: float) -> float | None:
    """The index price inside the option quotes themselves (call minus put), so both are equally old."""
    strikes = [k for right, k in quotes if right == "C" and ("P", k) in quotes and abs(k - near) <= 30]
    values = [k + quotes["C", k].mid - quotes["P", k].mid for k in strikes]
    if len(values) < 3 or abs(median(values) / near - 1) > 0.01:
        return None
    return median(values)


def find(look: Look, right: str, strike: float) -> tuple[Quote | None, bool]:
    """The quote of one contract, and whether it is estimated. The free feed leaves out strikes that end in 5.

    Such a price is rebuilt from the strikes 5 points below and above, by averaging their implied volatility.
    """
    if quote := look.quotes.get((right, strike)):
        return quote, False
    low, high = look.quotes.get((right, strike - 5)), look.quotes.get((right, strike + 5))
    if low is None or high is None:
        return None, False
    t = 2 / 24 / 365  # any short time works, because it is used in both directions
    ivs = [bs.implied_vol(right, q.mid, look.spot, q.strike, t, 0.0) for q in (low, high)]
    if ivs[0] is None or ivs[1] is None:
        return None, False
    mid = bs.price(right, look.spot, strike, t, (ivs[0] + ivs[1]) / 2, 0.0)
    half = (low.ask - low.bid + high.ask - high.bid) / 4
    return Quote(strike, right, low.expiration, max(mid - half, 0.0), mid + half, 0.0, 0.0), True


class YahooSource:
    """A failed download gives None, so the next run asks again. On a holiday there is no chain for today."""

    def _closes(self, period: str) -> dict[date, float]:
        return {d.date(): float(c) for d, c in yf.Ticker("^GSPC").history(period=period)["Close"].dropna().items()}

    def look(self, now: datetime) -> Look | None:
        try:
            return self._look(now)
        except Exception as error:  # yfinance raises many unrelated types
            log.warning("Bot trial: no market data (%s)", type(error).__name__)
            return None

    def _look(self, now: datetime) -> Look | None:
        """None when the market is closed or any part of the data is missing or old."""
        today = now.astimezone(bots.NEW_YORK).date()
        chain = yf.Ticker("^SPX").option_chain(today.isoformat())
        index = chain.underlying
        age = now - datetime.fromtimestamp(index["regularMarketTime"], UTC)
        if index.get("marketState") != "REGULAR" or age > OLDEST_QUOTE:
            return None
        quotes = {}
        for right, frame in (("C", chain.calls), ("P", chain.puts)):
            for row in frame.itertuples():
                if str(row.contractSymbol).startswith("SPXW") and pd.notna(row.bid) and 0 < row.bid <= row.ask:
                    quotes[right, float(row.strike)] = Quote(float(row.strike), right, today, float(row.bid),
                                                             float(row.ask), 0.0, 0.0)
        spot = implied_spot(quotes, float(index["regularMarketPrice"]))
        vix = yf.Ticker("^VIX").history(period="1d", interval="5m")["Close"].dropna()
        closes = [c for d, c in sorted(self._closes("6mo").items()) if d < today]
        if spot is None or not len(vix) or vix.index[-1].date() != today or len(closes) < 60:
            return None
        return Look(spot, float(vix.iloc[-1]), closes, quotes)

    def close(self, day: date) -> float | None:
        try:
            return self._closes("3mo").get(day)
        except Exception as error:
            log.warning("Bot trial: no closing price (%s)", type(error).__name__)
            return None


def undecided(db: Session, now: datetime) -> bool:
    local = now.astimezone(bots.NEW_YORK)
    return (local.weekday() in bots.SANDWICH_DAYS and FIRST_LOOK <= local.time() < LAST_LOOK
            and db.get(TrialTrade, local.date()) is None)


def waiting(db: Session, now: datetime) -> bool:
    """Is there anything to do now? Cheap, so it can be asked often."""
    unsettled = db.scalars(select(TrialTrade.day).where(TrialTrade.status == "open"))
    return undecided(db, now) or any(settles(day, now) for day in unsettled)


def settles(day: date, now: datetime) -> bool:
    return now >= datetime.combine(day, SETTLE_FROM, bots.NEW_YORK)


def decide(day: date, look: Look, halted: bool = False) -> TrialTrade | None:
    """The decision of the day. None if a contract it needs has no quote yet."""
    row = TrialTrade(day=day, status="skipped", decided_at=utcnow(), spot=look.spot, vix=look.vix, legs=[])
    legs = bots.fly(bots.grid(look.spot), 10, 5)
    found = [find(look, right, strike) for _, right, strike in legs]
    quotes = [q for q, _ in found]
    if any(q is None for q in quotes):
        return None
    quantities = [n for n, _, _ in legs]
    credit = -sum(n * q.mid for n, q in zip(quantities, quotes, strict=True))
    row.credit = credit
    row.reason = "Trading is halted by the owner" if halted else bots.sandwich_problem(
        day, look.vix, look.spot, bots.moving_average(look.closes, look.spot), credit)
    if row.reason is None:
        row.status, row.credit = "open", net_cash(quotes, quantities, strategy()["execution"]["slippage"])
        row.fees = bots.COMMISSION_PER_LEG * len(legs)
        row.risk = round((5 - row.credit) * MULTIPLIER + row.fees, 2)
        row.legs = [{"right": q.right, "strike": q.strike, "quantity": n, "bid": round(q.bid, 3),
                     "ask": round(q.ask, 3), "estimated": estimated}
                    for (q, estimated), n in zip(found, quantities, strict=True)]
    return row


def settle(row: TrialTrade, close: float) -> None:
    value = sum(leg["quantity"] * max((close - leg["strike"]) * (1 if leg["right"] == "C" else -1), 0.0)
                for leg in row.legs)
    row.status, row.close = "closed", close
    row.pnl = round((row.credit + value) * MULTIPLIER - row.fees, 2)


def run(db: Session, now: datetime | None = None, source: Source | None = None) -> str:
    """Safe to call at any time and from two places at once. Returns what happened, without amounts."""
    now, source = now or datetime.now(UTC), source or YahooSource()
    if not waiting(db, now):
        return "nothing to do"
    done = []
    for row in db.scalars(select(TrialTrade).where(TrialTrade.status == "open")).all():
        if settles(row.day, now) and (close := source.close(row.day)):
            settle(row, close)
            done.append("settled")
    db.commit()
    if undecided(db, now):
        look = source.look(now)
        row = decide(now.astimezone(bots.NEW_YORK).date(), look, system_state(db).halted) if look else None
        if row is None:
            db.commit()
            return ", ".join([*done, "no complete quotes"])
        db.add(row)
        try:
            db.commit()
        except IntegrityError:  # the other scheduler decided this day a moment ago
            db.rollback()
        else:
            done.append("decided")
    return ", ".join(done) or "no closing price yet"


def summary(db: Session) -> dict[str, Any]:
    rows = db.scalars(select(TrialTrade).order_by(TrialTrade.day.desc())).all()
    closed = [r for r in rows if r.status == "closed"]
    traded = [r for r in rows if r.status != "skipped"]
    return {
        "days": len(rows), "trades": len(closed), "pnl": round(sum(r.pnl or 0 for r in closed), 2),
        "win_rate": round(100 * sum((r.pnl or 0) > 0 for r in closed) / len(closed), 1) if closed else None,
        "average_credit": round(sum(r.credit for r in traded) / len(traded), 2) if traded else None,
        "rows": [{"day": r.day, "status": r.status, "decided_at": r.decided_at, "reason": r.reason,
                  "spot": r.spot, "vix": r.vix, "credit": r.credit, "risk": r.risk, "close": r.close, "pnl": r.pnl,
                  "legs": r.legs} for r in rows],
    }
