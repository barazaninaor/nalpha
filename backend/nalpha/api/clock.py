"""Runs the trading cycle from inside the free web server, because GitHub starts scheduled jobs late or not at all.

The free server sleeps after 15 minutes without a visit. Any visit wakes it: the dashboard, or a GitHub start.
From then until the close it visits its own address every 10 minutes, so it stays awake for the trading day only.
Free hours are shared by every free Render service of the account (750 a month). This uses about 175 at most.
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading
import urllib.request
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from nalpha.cli import ran_recently, trading_hours
from nalpha.db import session

log = logging.getLogger(__name__)
EVERY = 600         # seconds between ticks
RUN = "trading-run"
LONGEST_RUN = 1500  # seconds: a run is stopped before another machine may treat it as dead


def awake_hours(now: datetime) -> bool:
    """From 8:00 New York, so one early visit is enough, until the close."""
    local = now.astimezone(ZoneInfo("America/New_York"))
    return local.weekday() < 5 and time(8) <= local.time() < time(16)


def run_once() -> None:
    """A separate process gives its memory back when it ends. The command itself allows one run at a time."""
    try:
        subprocess.run([sys.executable, "-m", "nalpha.cli", "cycle", "--trigger", "schedule"],
                       timeout=LONGEST_RUN, check=False)
    except subprocess.TimeoutExpired:
        log.warning("A trading run took too long and was stopped")


def tick(address: str, now: datetime) -> bool:
    """Returns True if a trading run was started."""
    if not awake_hours(now):
        return False
    with urllib.request.urlopen(f"{address}/health", timeout=60) as reply:
        reply.read()
    if not trading_hours(now):
        return False
    with session() as db:
        if ran_recently(db, now):
            return False
    if any(t.name == RUN for t in threading.enumerate()):
        return False
    # In its own thread, so a slow run does not stop the visits that keep the server awake.
    threading.Thread(target=run_once, name=RUN, daemon=True).start()
    return True


def keep_time(address: str, stop: threading.Event) -> None:
    while not stop.wait(EVERY):
        try:
            tick(address, datetime.now(UTC))
        except Exception as error:  # one failed tick must not end the day
            log.warning("Clock tick failed (%s)", type(error).__name__)
