"""Strategy Validator: independent of the agents that trade. Can only judge a result, never improve it.

A result is supported only if it passes every check. One failed check is enough to call it unproven.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from math import sqrt
from typing import Any

import numpy as np

MIN_TRADES = 100
MIN_T = 3.0  # stricter than the usual 2, because many variants are tested and the best one is partly luck
LUCKY_SHARE = 0.05


def money(value: float) -> str:
    return f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def review(trades: Sequence[tuple[date, float]], halted: bool = False,
           sharpe: tuple[float, float] | None = None, cheaper: float | None = None) -> dict[str, Any]:
    """`trades` holds (opening day, profit after costs). `sharpe` is (strategy, holding the market).
    `cheaper` is the profit when the modelled options are priced 10% lower in volatility."""
    ordered = [p for _, p in sorted(trades, key=lambda t: t[0])]
    if len(ordered) < 3:
        return {"verdict": "unproven", "checks": [
            {"name": "Enough trades", "passed": False, "note": f"{len(ordered)} trades, {MIN_TRADES} needed"}]}
    pnl = np.array(ordered)
    total, half = float(pnl.sum()), len(pnl) // 2
    first, second = float(pnl[:half].sum()), float(pnl[half:].sum())
    deviation = float(pnl.std(ddof=1))
    t = float(pnl.mean()) / deviation * sqrt(len(pnl)) if deviation else 0.0
    lucky = max(1, round(len(pnl) * LUCKY_SHARE))
    without = float(np.sort(pnl)[:-lucky].sum())
    checks = [
        ("Profitable after costs", total > 0, f"{money(total)}"),
        ("Enough trades", len(pnl) >= MIN_TRADES, f"{len(pnl)} trades, {MIN_TRADES} needed"),
        ("Profitable in both halves", first > 0 and second > 0, f"{money(first)}, then {money(second)}"),
        ("Unlikely to be luck", t >= MIN_T, f"t = {t:.1f}, {MIN_T:.0f} needed"),
        ("Not carried by a few trades", without > 0, f"{money(without)} without the best {lucky}"),
        ("Never hit the drawdown halt", not halted, "Halted" if halted else "Not halted"),
    ]
    if sharpe:
        checks.append(("Better than holding the market", sharpe[0] > sharpe[1],
                       f"Sharpe {sharpe[0]:.2f}, against {sharpe[1]:.2f} for SPY"))
    if cheaper is not None:
        checks.append(("Survives cheaper options", cheaper > 0, f"{money(cheaper)} with volatility 10% lower"))
    verdict = "rejected" if total <= 0 else "supported" if all(c[1] for c in checks) else "unproven"
    return {"verdict": verdict, "checks": [{"name": n, "passed": bool(p), "note": note} for n, p, note in checks]}
