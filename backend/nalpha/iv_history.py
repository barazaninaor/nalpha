"""The IV of the past year, without days that are data errors.

IBKR sometimes returns one absurd day: QQQ at 126% on 2026-11-30, between 32% and 24%. As the high of the year,
one such day keeps IV Rank near zero for a whole year.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import Subquery, func, or_, select

from nalpha.db import IvHistory

SPIKE = 1.8  # a day this many times above the highest of the 3 days before and the 3 days after is an error


def past_year(today: date) -> Subquery:
    """Symbol, day and IV. A rise that lasts stays, and so does the newest day, which has nothing after it yet."""
    order = {"partition_by": IvHistory.symbol, "order_by": IvHistory.day}
    days = select(IvHistory.symbol, IvHistory.day, IvHistory.iv,
                  func.max(IvHistory.iv).over(**order, rows=(-3, -1)).label("before"),
                  func.max(IvHistory.iv).over(**order, rows=(1, 3)).label("after"),
                  ).where(IvHistory.day >= today - timedelta(days=366), IvHistory.day < today).subquery()
    return select(days.c.symbol, days.c.day, days.c.iv).where(or_(
        days.c.before.is_(None), days.c.after.is_(None),
        days.c.iv <= SPIKE * days.c.before, days.c.iv <= SPIKE * days.c.after)).subquery()
