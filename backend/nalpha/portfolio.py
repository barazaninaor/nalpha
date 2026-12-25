"""The owner's own portfolio: positions and account from IBKR, with Greeks, risk, returns and what needs a look.

IBKR gives the positions, their prices and their results. Greeks come from those prices, the stock price of the
Screener and the Black-Scholes model, so they are close to those of TWS but not the same. The bots have no part.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime
from math import gcd, inf, sqrt
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from nalpha import journal
from nalpha.config import strategy
from nalpha.db import FeedRow, OwnerSnapshot, ScreenerRow
from nalpha.feed import NEW_YORK, POSITIONS, account, utc
from nalpha.quant import black_scholes as bs
from nalpha.quant import payoff

MOVES = (-20, -10, -5, -3, 0, 3, 5, 10)  # percent, of the whole market
TARGET = {"iron_butterfly": 0.25}        # share of the maximum profit at which the course closes. Others: half
ONE, ALL, CASH = 5, 50, 40               # percent of the portfolio: most in one trade, most in all, least in cash
SOON = 7                                 # days before expiration
SIMULATIONS = 5000


Held = tuple[dict[str, Any], dict[str, float], dict[str, Any]]  # a position, its Greeks, facts of its symbol


def greeks_of(item: dict[str, Any], spot: float | None, near: float | None,
              today: date) -> dict[str, float] | None:
    """Greeks of one contract, and the volatility that explains its price."""
    if not item["right"]:
        return {"delta": 1.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0, "iv": near or 0.0}
    if not spot:
        return None
    rate = strategy()["pricing"]["risk_free_rate"]
    t = max((date.fromisoformat(item["expiration"]) - today).days, 0.5) / 365
    iv = bs.implied_vol(item["right"], item["price"] or 0, spot, item["strike"], t, rate) or near
    return {**bs.greeks(item["right"], spot, item["strike"], t, iv, rate), "iv": iv} if iv else None


def worth(item: dict[str, Any], greeks: dict[str, float], spot: float, today: date, shift: float) -> float:
    """Model value of one contract or share. `shift` is relative: 0.2 means IV up by a fifth."""
    if not item["right"]:
        return spot
    t = max((date.fromisoformat(item["expiration"]) - today).days, 0) / 365
    rate = strategy()["pricing"]["risk_free_rate"]
    return bs.price(item["right"], spot, item["strike"], t, greeks["iv"] * (1 + shift), rate)


def crossings(held: dict[journal.Key, float], cash: float) -> list[float]:
    """Break-even prices at expiration."""
    knots = sorted({0.0, *(k for _, k in held)})
    knots.append(knots[-1] * 3 + 1)
    found = []
    for low, high in zip(knots, knots[1:], strict=False):
        a, b = journal.result_at(held, cash, low), journal.result_at(held, cash, high)
        if a * b < 0:
            found.append(round(low + (high - low) * a / (a - b), 2))
    return found


def limited(value: float) -> float | None:
    return round(value, 2) if abs(value) < inf else None


def group_json(items: list[dict[str, Any]], facts: dict[str, Any], today: date, size: float,
               shares: float) -> dict[str, Any]:
    """All contracts of one symbol and expiration, seen as one trade."""
    first = items[0]
    held = {(i["right"], i["strike"]): i["quantity"] for i in items}
    cash = -sum(i["quantity"] * i["cost"] for i in items)  # received when positive
    spot, name = facts.get("last"), journal.shape(held)
    near = facts["iv"] / 100 if facts.get("iv") else None
    parts = [(i, greeks_of(i, spot, near, today)) for i in items]
    profit, loss = journal.extremes(held, cash, first["multiplier"])
    pnl = round(sum(i["pnl"] for i in items), 2)
    days = (date.fromisoformat(first["expiration"]) - today).days if first["expiration"] else None
    naked = -sum(q for (right, _), q in held.items() if right == "C") * 100
    covered = 0 < naked <= shares
    known = all(g for _, g in parts)
    total = {n: round(sum(i["quantity"] * i["multiplier"] * g[n] for i, g in parts), 2)
             for n in ("delta", "gamma", "theta", "vega")} if known else None
    chance = None
    if known and spot and first["right"] and days is not None:
        t, vol = max(days, 0.5) / 365, float(np.mean([g["iv"] for _, g in parts]))
        prices, weights = payoff.expiry_grid(spot, vol, t, strategy()["pricing"]["risk_free_rate"])
        chance = round(100 * float(sum(w for p, w in zip(prices, weights, strict=True)
                                       if journal.result_at(held, cash, float(p)) > 0)))
    row = {"symbol": first["symbol"], "expiration": first["expiration"], "days": days,
           "strategy": "covered_call" if covered and name == "short_call" else name,
           "contracts": gcd(*(int(abs(q)) for q in held.values())) or 1, "spot": spot,
           "legs": [{"right": i["right"], "strike": i["strike"], "quantity": i["quantity"], "price": i["price"],
                     "value": i["value"], "pnl": i["pnl"],
                     **({n: round(g[n], 4) for n in ("delta", "gamma", "theta", "vega", "iv")} if g else {})}
                    for i, g in parts],
           "opened_for": round(cash, 2), "value": round(sum(i["value"] for i in items), 2), "pnl": pnl,
           "max_profit": limited(profit), "max_loss": None if covered else limited(loss),
           "covered": covered, "break_evens": crossings(held, cash) if first["right"] else [],
           "chance": chance, "greeks": total, "earnings": facts.get("earnings")}
    row["alerts"] = alerts(row, size)
    return row


def alerts(row: dict[str, Any], size: float) -> list[dict[str, str]]:
    """Reasons to look at a trade now, from the course's rules for managing. They are not orders."""
    found, option = [], row["expiration"] is not None

    def say(kind: str, text: str) -> None:
        found.append({"kind": kind, "text": text})
    profit, loss = row["max_profit"], row["max_loss"]
    if option and loss is None and not row["covered"]:
        say("risk", "The loss has no limit.")
    if option and loss and size and 100 * loss / size > ONE:
        say("risk", f"It can lose {100 * loss / size:.1f}% of the portfolio. The course stops at {ONE}%.")
    target = TARGET.get(row["strategy"], 0.5)
    if option and profit and row["pnl"] >= target * profit > 0:
        say("profit", f"It earned {100 * row['pnl'] / profit:.0f}% of its maximum profit. "
                      f"The course closes at {100 * target:.0f}%.")
    if option and loss and row["pnl"] <= -0.5 * loss:
        say("risk", f"It lost {-100 * row['pnl'] / loss:.0f}% of the most it can lose.")
    for leg in row["legs"]:
        if row["spot"] and leg["quantity"] < 0 and leg["right"]:
            inside = row["spot"] - leg["strike"] if leg["right"] == "C" else leg["strike"] - row["spot"]
            if inside > 0:
                say("risk", f"The sold {leg['strike']:g}{leg['right']} is in the money, so it can be assigned.")
    if option and row["days"] <= SOON:
        say("time", "Expires today." if row["days"] <= 0 else
            f"Expires in {row['days']} day{'s' if row['days'] > 1 else ''}. Decide whether to close or roll.")
    if option and row["earnings"] and row["earnings"][:10] <= row["expiration"] and row["days"] >= 0:
        say("time", f"Earnings on {row['earnings'][:10]}, before expiration.")
    return found


def stress(items: list[Held], today: date) -> list[dict[str, Any]]:
    """The change in value today if the market moves. Each symbol moves by its beta. IV rises by twice a fall, and
    drops by as much as a rise, both relative. For example, a 10% fall turns an IV of 20 into 24."""
    rows = []
    for move in MOVES:
        shift = -2 * move / 100 if move < 0 else -move / 100
        total = 0.0
        for item, greeks, facts in items:
            spot, beta = facts["last"], facts.get("beta") if facts.get("beta") is not None else 1.0
            there = max(spot * (1 + beta * move / 100), 0.01)
            total += item["quantity"] * item["multiplier"] * (
                worth(item, greeks, there, today, shift) - worth(item, greeks, spot, today, 0))
        rows.append({"move": move, "change": round(total, 2)})
    return rows


def bad_day(items: list[Held], market: float) -> dict[str, float]:
    """One day simulated many times from delta, gamma and theta: the loss on 1 day in 20, and the average
    beyond it. Symbols move together through their beta, and each also by itself."""
    random = np.random.default_rng(7)
    common, total = random.standard_normal(SIMULATIONS), np.zeros(SIMULATIONS)
    by_symbol = defaultdict(list)
    for item, greeks, facts in items:
        by_symbol[item["symbol"]].append((item, greeks, facts))
    for parts in by_symbol.values():
        facts = parts[0][2]
        beta = facts.get("beta") if facts.get("beta") is not None else 1.0
        daily = (facts.get("realized") or facts.get("iv") or 100 * market * sqrt(252)) / 100 / sqrt(252)
        shared = min(abs(beta) * market, daily) * (1 if beta >= 0 else -1)
        moves = facts["last"] * (shared * common
                                 + sqrt(daily ** 2 - shared ** 2) * random.standard_normal(SIMULATIONS))
        for item, g, _ in parts:
            size = item["quantity"] * item["multiplier"]
            total += size * (g["delta"] * moves + g["gamma"] * moves ** 2 / 2 + g["theta"])
    edge = float(np.quantile(total, 0.05))
    return {"loss": round(max(-edge, 0), 2), "beyond": round(max(-float(total[total <= edge].mean()), 0), 2)}


def returns(rows: list[OwnerSnapshot], now_size: float | None, today: date) -> dict[str, Any]:
    """Returns from the daily account values. Money that was put in or taken out is not separated."""
    points = [(r.day, r.size, r.benchmark) for r in rows]
    if not points:
        return {"curve": [], "periods": [], "drawdown_pct": 0.0, "worst_pct": 0.0, "since": None}
    size = now_size or points[-1][1]
    first, base = points[0], next((b for *_, b in points if b), None)

    def before(day: date) -> tuple[float, bool]:
        """The last value before a day, and whether the record really goes back that far."""
        earlier = [p for p in points if p[0] < day]
        return (earlier[-1][1], True) if earlier else (first[1], False)
    starts = {"Today": today, "This month": today.replace(day=1), "This year": date(today.year, 1, 1)}
    periods = []
    for name, day in starts.items():
        start, full = before(day)
        periods.append({"name": name, "pnl": round(size - start, 2), "pct": round(100 * (size / start - 1), 2),
                        "full": full})
    periods.append({"name": "Since the start", "pnl": round(size - first[1], 2),
                    "pct": round(100 * (size / first[1] - 1), 2), "full": True})
    peak, worst = 0.0, 0.0
    for value in [*(p[1] for p in points), size]:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return {"curve": [{"day": day, "nalpha": round(100 * (value / first[1] - 1), 2),
                       "spy": round(100 * (spy / base - 1), 2) if spy and base else None}
                      for day, value, spy in points],
            "periods": periods, "drawdown_pct": round(-100 * (size / peak - 1), 2),
            "worst_pct": round(-100 * worst, 2), "since": first[0]}


def differences(items: list[dict[str, Any]], still_open: list[journal.Trade]) -> list[dict[str, Any]]:
    """Contracts that IBKR holds and the transactions do not explain, or the other way round."""
    count: dict[tuple[str, str, str, float], list[float]] = defaultdict(lambda: [0.0, 0.0])
    for i in items:
        count[(i["symbol"], i["expiration"] or "", i["right"], i["strike"])][0] += i["quantity"]
    for trade in still_open:
        for (right, strike), quantity in trade.held.items():
            day = trade.expiration.isoformat() if trade.expiration else ""
            count[(trade.symbol, day, right, strike)][1] += quantity
    return [{"symbol": symbol, "expiration": day or None, "right": right, "strike": strike,
             "ibkr": a, "written": b}
            for (symbol, day, right, strike), (a, b) in sorted(count.items()) if a != b]


def totals(groups: list[dict[str, Any]], usable: list[Any], found: dict[str, Any], market: float,
           today: date) -> dict[str, Any]:
    size, at_risk = found["size"], found["at_risk"]
    sums = {n: round(sum(g["greeks"][n] for g in groups if g["greeks"]), 2) for n in ("gamma", "theta", "vega")}
    dollars = sum(i["quantity"] * i["multiplier"] * g["delta"] * f["last"] for i, g, f in usable)
    weighted = sum(i["quantity"] * i["multiplier"] * g["delta"] * f["last"]
                   * (f["beta"] if f.get("beta") is not None else 1.0) for i, g, f in usable)
    by_symbol: dict[str, float] = defaultdict(float)
    for g in groups:
        if g["expiration"] and g["max_loss"]:
            by_symbol[g["symbol"]] += g["max_loss"]
    return {**sums, "delta_dollars": round(dollars, 2), "market_1pct": round(weighted / 100, 2),
            "risk_pct": round(100 * at_risk / size, 1), "cash_pct": round(100 * found["cash"] / size, 1),
            "stress": stress(usable, today), "bad_day": bad_day(usable, market) if usable else None,
            "by_symbol": [{"symbol": s, "loss": round(v, 2), "pct": round(100 * v / size, 1)}
                          for s, v in sorted(by_symbol.items(), key=lambda item: -item[1])],
            "limits": {"one": ONE, "all": ALL, "cash": CASH}}


def view(db: Session, now: datetime, close_of: Callable[[str, date], float | None]) -> dict[str, Any]:
    """Everything the owner's Portfolio page shows."""
    today = now.astimezone(NEW_YORK).date()
    state, stored = account(db, now), db.get(FeedRow, POSITIONS)
    items = stored.data["items"] if stored else []
    found = state["account"]
    benchmark = strategy()["benchmark"]
    wanted = {i["symbol"] for i in items} | {benchmark}
    facts = {r.symbol: r.row for r in db.scalars(select(ScreenerRow).where(ScreenerRow.symbol.in_(wanted)))
             if r.row}
    shares = defaultdict(float)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        if not item["right"]:
            shares[item["symbol"]] += item["quantity"]
        grouped[(item["symbol"], item["expiration"] or "")].append(item)
    size = found["size"] if found else 0
    groups = [group_json(sorted(parts, key=lambda i: (i["strike"], i["right"])), facts.get(symbol, {}), today,
                         size, shares[symbol]) for (symbol, _), parts in sorted(grouped.items())]
    usable, left_out = [], set()
    for item in items:
        row = facts.get(item["symbol"], {})
        near = row["iv"] / 100 if row.get("iv") else None
        greeks = greeks_of(item, row.get("last"), near, today)
        if greeks and row.get("last"):
            usable.append((item, greeks, row))
        else:
            left_out.add(item["symbol"])
    spy = facts.get(benchmark, {})
    market = (spy.get("realized") or spy.get("iv") or 16) / 100 / sqrt(252)
    closed, still_open = journal.ledger(journal.everything(db), today, close_of)
    snapshots = list(db.scalars(select(OwnerSnapshot).order_by(OwnerSnapshot.day)))
    groupings = {"by_strategy": lambda t: t.strategy, "by_symbol": lambda t: t.symbol,
                 "by_month": lambda t: t.closed_at.astimezone(NEW_YORK).strftime("%Y-%m")}
    performance = {"overall": journal.summary(closed)}
    for name, key in groupings.items():
        parts = defaultdict(list)
        for trade in closed:
            parts[key(trade)].append(trade)
        performance[name] = {k: s for k, v in sorted(parts.items()) if (s := journal.summary(v))}
    return {"connected": state["connected"], "account": found,
            "at": utc(stored.answered_at) if stored and stored.answered_at else None,
            "positions": groups, "risk": totals(groups, usable, found, market, today) if found and size else None,
            "left_out": sorted(left_out), "returns": returns(snapshots, size or None, today),
            "closed": [journal.trade_json(t) for t in reversed(closed)], "performance": performance,
            "differences": differences(items, still_open) if stored else []}
