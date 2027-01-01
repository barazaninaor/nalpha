"""The owner's named watchlists: why a symbol is there, and what to wait for. The bot does not read them."""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nalpha.db import ScreenerRow, WatchItem, Watchlist

STARS = "stars"  # the list the star button fills. It always exists
FIRST = {STARS: "Watchlist", "sell-premium": "Sell Premium", "wait-iv-rank": "Wait for IV Rank",
         "long-term-puts": "Long-Term Puts", "avoid-now": "Avoid Now"}
METRICS = {"iv_rank": "iv_rank", "price": "last", "rsi": "rsi"}  # the name in a trigger, and in a Screener row


class NoList(ValueError):
    """The list does not exist, or may not be changed this way."""


def seed(db: Session) -> None:
    """The first lists, once. A list that the owner deletes later does not come back."""
    if db.get(Watchlist, STARS):
        return
    try:
        db.add_all(Watchlist(id=key, name=name, place=i) for i, (key, name) in enumerate(FIRST.items()))
        db.commit()
    except IntegrityError:  # another request made them a moment before
        db.rollback()


def reached(trigger: dict[str, Any] | None, now: float | None) -> bool | None:
    """None when there is nothing to wait for, or the number is not known."""
    if not trigger or now is None:
        return None
    return now >= trigger["value"] if trigger["side"] == "above" else now <= trigger["value"]


def view(db: Session) -> list[dict[str, Any]]:
    seed(db)
    items = db.scalars(select(WatchItem).order_by(WatchItem.symbol)).all()
    wanted = {i.symbol for i in items}
    rows = {s: row for s, row in db.execute(select(ScreenerRow.symbol, ScreenerRow.row)
                                            .where(ScreenerRow.symbol.in_(wanted)))} if wanted else {}

    def show(item: WatchItem) -> dict[str, Any]:
        now = rows.get(item.symbol, {}).get(METRICS[item.trigger["metric"]]) if item.trigger else None
        return {"symbol": item.symbol, "note": item.note, "trigger": item.trigger, "added_on": item.added_on,
                "now": now, "met": reached(item.trigger, now)}
    return [{"id": w.id, "name": w.name, "items": [show(i) for i in items if i.list_id == w.id]}
            for w in db.scalars(select(Watchlist).order_by(Watchlist.place, Watchlist.name))]


def name_list(db: Session, key: str, name: str) -> None:
    """Makes a list, or renames it when it exists."""
    seed(db)
    lists = db.scalars(select(Watchlist)).all()
    if any(w.name.lower() == name.lower() and w.id != key for w in lists):
        raise NoList("Another list has this name")
    if found := next((w for w in lists if w.id == key), None):
        found.name = name
    else:
        db.add(Watchlist(id=key, name=name, place=max(w.place for w in lists) + 1))
    db.commit()


def delete_list(db: Session, key: str) -> None:
    if key == STARS:
        raise NoList("The star button uses this list, so it stays")
    if (found := db.get(Watchlist, key)) is None:
        raise NoList("This list does not exist")
    for item in db.scalars(select(WatchItem).where(WatchItem.list_id == key)):
        db.delete(item)
    db.flush()
    db.delete(found)
    db.commit()


def put(db: Session, key: str, symbol: str, changes: dict[str, Any], today: date) -> None:
    """Adds a symbol, or changes the note or trigger that was sent. Everything else stays."""
    seed(db)
    if db.get(Watchlist, key) is None:
        raise NoList("This list does not exist")
    item = db.get(WatchItem, (key, symbol))
    if item is None:
        item = WatchItem(list_id=key, symbol=symbol, note="", trigger=None, added_on=today)
        db.add(item)
    for name, value in changes.items():
        setattr(item, name, value)
    db.commit()


def remove(db: Session, key: str, symbol: str) -> None:
    if item := db.get(WatchItem, (key, symbol)):
        db.delete(item)
        db.commit()


def keep_stars(db: Session, symbols: list[str], today: date) -> None:
    """Stars that were saved in a browser. Sending them again changes nothing."""
    seed(db)
    for symbol in dict.fromkeys(symbols):
        if db.get(WatchItem, (STARS, symbol)) is None:
            db.add(WatchItem(list_id=STARS, symbol=symbol, note="", trigger=None, added_on=today))
    db.commit()
