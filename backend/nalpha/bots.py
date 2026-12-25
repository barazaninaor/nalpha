"""Backtest of Option Alpha's public example bots (optionalpha.com/examples), rules as published.

Real 15-minute S&P 500 and VIX1D prices. SPX option quotes are modelled: VIX1D gives the expected move
of one trading day, and it is spread over the day the way S&P 500 variance really is. One contract each.
The fifth example, Overnight Gamma Scalper, needs historical open interest and cannot be tested here.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from math import sqrt
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from nalpha.agents import validator
from nalpha.data.synthetic import smile_iv
from nalpha.quant import black_scholes as bs

NEW_YORK = ZoneInfo("America/New_York")
SLOTS = 26  # 15-minute candles in a full session
MODEL = {"put_skew": 0.12, "call_skew": -0.03}
SLIPPAGE_PER_LEG = 0.05     # dollars per share, each way
COMMISSION_PER_LEG = 1.30   # dollars per contract, exchange fees included
Legs = list[tuple[int, str, float]]  # quantity, right, strike

FOMC = {date.fromisoformat(d) for d in (
    "2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13 2024-01-31 2024-03-20 2024-05-01 "
    "2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18 2025-01-29 2025-03-19 2025-05-07 2025-06-18 "
    "2025-07-30 2025-09-17 2025-10-29 2025-12-10 2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 "
    "2026-09-16 2026-10-28 2026-12-09").split()}
CPI = {date.fromisoformat(d) for d in (
    "2023-05-10 2023-06-13 2023-07-12 2023-08-10 2023-09-13 2023-10-12 2023-11-14 2023-12-12 2024-01-11 "
    "2024-02-13 2024-03-12 2024-04-10 2024-05-15 2024-06-12 2024-07-11 2024-08-14 2024-09-11 2024-10-10 "
    "2024-11-13 2024-12-11 2025-01-15 2025-02-12 2025-03-12 2025-04-10 2025-05-13 2025-06-11 2025-07-15 "
    "2025-08-12 2025-09-11 2025-10-24 2025-12-18 2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 "
    "2026-06-10 2026-07-14 2026-08-12 2026-09-11 2026-10-14 2026-11-10 2026-12-10").split()}


@dataclass
class Day:
    day: date
    spx: np.ndarray    # SLOTS x open, high, low, close
    vix1d: np.ndarray  # value at the start of each slot
    vix: np.ndarray


def slot(at: time) -> int:
    return (at.hour * 60 + at.minute - 570) // 15


def full_days(raw: dict[str, dict[datetime, tuple[float, ...]]]) -> list[Day]:
    """Complete sessions only. Half days and days with gaps in the data are left out."""
    grouped: dict[date, dict[str, dict[int, tuple[float, ...]]]] = {}
    for name, rows in raw.items():
        for stamp, bar in rows.items():
            local = stamp.astimezone(NEW_YORK)
            bar = tuple(float(v) for v in bar)  # IBKR sends decimals
            grouped.setdefault(local.date(), {}).setdefault(name, {})[slot(local.time())] = bar
    days = []
    for day, series in sorted(grouped.items()):
        if all(set(range(SLOTS)) <= set(series.get(n, {})) for n in ("SPX", "VIX1D", "VIX")):
            days.append(Day(day, np.array([series["SPX"][i] for i in range(SLOTS)]),
                            *(np.array([series[n][i][0] for i in range(SLOTS)]) for n in ("VIX1D", "VIX"))))
    return days


class Pricer:
    def __init__(self, days: list[Day], iv_factor: float = 1.0) -> None:
        self.iv_factor = iv_factor
        inside = np.array([np.log(d.spx[:, 3] / d.spx[:, 0]) ** 2 for d in days]).mean(axis=0)
        night = np.mean([np.log(b.spx[0, 0] / a.spx[-1, 3]) ** 2 for a, b in zip(days, days[1:], strict=False)])
        total = inside.sum() + night
        self.left = np.append(np.cumsum(inside[::-1])[::-1], 0.0) / total  # share of a day's variance left

    def sd(self, day: Day, at: int, extra_days: int) -> float:
        """Expected move to expiration, as a fraction of the price."""
        now = day.vix1d[min(at, SLOTS - 1)] / 100 / sqrt(252) * self.iv_factor
        return now * sqrt(max(self.left[at] + extra_days, 1e-9))

    def value(self, legs: Legs, day: Day, at: int, extra_days: int) -> float:
        spot = day.spx[at, 0] if at < SLOTS else day.spx[-1, 3]
        if at >= SLOTS and not extra_days:
            return sum(n * max((spot - k) * (1 if r == "C" else -1), 0.0) for n, r, k in legs)
        sd = self.sd(day, at, extra_days)
        return sum(n * bs.price(r, spot, k, 1.0, smile_iv(sd, spot, k, 1.0, MODEL), 0.0) for n, r, k in legs)


def fly(center: float, wing: float, body: float = 0.0) -> Legs:
    return [(-1, "P", center - body), (1, "P", center - wing), (-1, "C", center + body), (1, "C", center + wing)]


@dataclass
class Trade:
    day: date
    credit: float
    risk: float  # dollars
    pnl: float   # dollars


def close_out(legs: Legs, credit: float, value: float, width: float, day: date, traded: bool) -> Trade:
    """`credit` and `value` at mid. A trade held to cash settlement pays no exit costs."""
    slippage, fees = SLIPPAGE_PER_LEG * len(legs), COMMISSION_PER_LEG * len(legs)
    cost = 100 * slippage + fees
    pnl = 100 * (credit + value) - cost * (2 if traded else 1)
    return Trade(day, credit, 100 * (width - credit) + cost, pnl)


def grid(price: float) -> float:
    return 5 * round(price / 5)


def wifly(days: list[Day], i: int, p: Pricer) -> Trade | None:
    if i + 1 >= len(days):
        return None
    today, following, at = days[i], days[i + 1], slot(time(13, 30))
    if {today.day, following.day} & (FOMC | CPI) or today.vix[at] >= 25:
        return None
    legs = fly(grid(today.spx[at, 0]), 30)
    credit = -p.value(legs, today, at, 1)
    if credit / (30 - credit) < 1.8:
        return None
    for day, start, extra in ((today, at + 1, 1), (following, 1, 0)):
        for now in range(start, SLOTS):
            value = p.value(legs, day, now, extra)
            if credit + value >= 0.15 * credit:
                return close_out(legs, credit, value, 30, today.day, True)
    return close_out(legs, credit, p.value(legs, following, SLOTS, 0), 30, today.day, False)


def opening_range(days: list[Day], i: int, p: Pricer) -> Trade | None:
    today = days[i]
    high, low = today.spx[:4, 1].max(), today.spx[:4, 2].min()
    if today.day in FOMC or high / low - 1 < 0.002:
        return None
    for at in range(slot(time(10, 30)) + 1, slot(time(12, 0)) + 1):
        price = today.spx[at, 0]
        if price > high:
            short = 5 * np.floor(low / 5)
            legs: Legs = [(-1, "P", short), (1, "P", short - 15)]
        elif price < low:
            short = 5 * np.ceil(high / 5)
            legs = [(-1, "C", short), (1, "C", short + 15)]
        else:
            continue
        credit = -p.value(legs, today, at, 0)
        if credit <= SLIPPAGE_PER_LEG * 2:
            return None
        return close_out(legs, credit, p.value(legs, today, SLOTS, 0), 15, today.day, False)
    return None


def sandwich(days: list[Day], i: int, p: Pricer) -> Trade | None:
    today, at = days[i], slot(time(13, 45))
    if today.vix[at] >= 24:
        return None
    legs = fly(grid(today.spx[at, 0]), 10, 5)
    credit = -p.value(legs, today, at, 0)
    if credit < 2.5:  # reward/risk of 100% on a $5 width
        return None
    return close_out(legs, credit, p.value(legs, today, SLOTS, 0), 5, today.day, False)


SANDWICH_DAYS = (0, 1, 3, 4)  # not Wednesday


def moving_average(closes: Sequence[float], price: float, days: int = 10) -> float:
    """Exponential average that counts the current price as today's close."""
    average = closes[0]
    for value in [*closes[1:], price]:
        average += (value - average) * 2 / (days + 1)
    return float(average)


def sandwich_problem(day: date, vix: float, price: float, average: float, credit: float) -> str | None:
    """Why the filtered version stays out today. The backtest and the live trial both ask here."""
    if day.weekday() not in SANDWICH_DAYS:
        return "No trades on Wednesday"
    if vix > 20:
        return "VIX is above 20"
    if price <= average:
        return "The S&P 500 is below its 10-day average"
    if credit < 0.95 * (5 - credit):
        return "The credit is below 95% of the risk"
    return None


def filtered_sandwich(days: list[Day], i: int, p: Pricer) -> Trade | None:
    today, at = days[i], slot(time(13, 45))
    if i < 10:
        return None
    price = today.spx[at, 0]
    legs = fly(grid(price), 10, 5)
    credit = -p.value(legs, today, at, 0)
    average = moving_average([d.spx[-1, 3] for d in days[max(0, i - 60):i]], price)
    if sandwich_problem(today.day, today.vix[at], price, average, credit):
        return None
    return close_out(legs, credit, p.value(legs, today, SLOTS, 0), 5, today.day, False)


def flat_flyer(days: list[Day], i: int, p: Pricer) -> Trade | None:
    if i == 0:
        return None
    today, at = days[i], slot(time(10, 0))
    previous, price = days[i - 1].spx[-1, 3], today.spx[at, 0]
    if abs(price / previous - 1) > today.vix1d[at] / 100 / sqrt(252):
        return None
    legs = fly(grid(previous), 10)
    credit = -p.value(legs, today, at, 0)
    if credit >= 9.65:
        return None
    return close_out(legs, credit, p.value(legs, today, SLOTS, 0), 10, today.day, False)


FILTERED = "1:45pm Sandwich, filtered"
BOTS: dict[str, tuple[Callable[[list[Day], int, Pricer], Trade | None], str]] = {
    "WiFly 1DTE $60 Wide": (wifly, "1DTE iron butterfly at 1:30pm, closed at 15% profit"),
    "Opening Range Breakout": (opening_range, "0DTE credit spread after a breakout of the first hour"),
    "1:45pm Sandwich": (sandwich, "0DTE $10 wide iron condor at 1:45pm, held to expiration"),
    FILTERED: (filtered_sandwich, "The Sandwich only with VIX up to 20, a rising S&P 500 and 95% reward/risk"),
    "Flat Flyer": (flat_flyer, "0DTE iron butterfly at yesterday's close, held to expiration"),
}


def summarize(trades: list[Trade], sessions: int) -> dict[str, Any]:
    if not trades:
        return {"trades": 0, "sessions": sessions}
    pnl = np.array([t.pnl for t in trades])
    curve = np.cumsum(pnl)
    losses = -pnl[pnl < 0].sum()
    half = len(pnl) // 2
    return {
        "trades": len(trades), "sessions": sessions, "win_rate": round(float((pnl > 0).mean()) * 100, 1),
        "pnl": round(float(pnl.sum())), "average_pnl": round(float(pnl.mean()), 1),
        "average_credit": round(float(np.mean([t.credit for t in trades])), 2),
        "average_risk": round(float(np.mean([t.risk for t in trades]))),
        "return_on_risk_pct": round(float(pnl.sum() / sum(t.risk for t in trades)) * 100, 2),
        "profit_factor": round(float(pnl[pnl > 0].sum() / losses), 2) if losses else None,
        "max_drawdown": round(float((np.maximum.accumulate(np.append(0, curve)) - np.append(0, curve)).max())),
        "first_half": round(float(pnl[:half].sum())), "second_half": round(float(pnl[half:].sum())),
        "t_stat": round(float(pnl.mean() / pnl.std(ddof=1) * sqrt(len(pnl))), 2) if len(pnl) > 2 else 0.0,
    }


def run(days: list[Day]) -> dict[str, dict[str, Any]]:
    pricer, cheap = Pricer(days), Pricer(days, 0.9)
    span = {"kind": "bot", "start": days[0].day.isoformat(), "end": days[-1].day.isoformat()}
    results = {}
    for name, (rule, plan) in BOTS.items():
        trades = [t for i in range(len(days)) if (t := rule(days, i, pricer))]
        cheaper = sum(t.pnl for i in range(len(days)) if (t := rule(days, i, cheap)))
        curve = np.cumsum([t.pnl for t in trades])
        results[name] = {**span, **summarize(trades, len(days)), "plan": plan,
                         "validation": validator.review([(t.day, t.pnl) for t in trades], cheaper=cheaper),
                         "curve": [{"day": t.day.isoformat(), "pnl": round(float(c))}
                                   for t, c in zip(trades, curve, strict=True)]}
    return results
