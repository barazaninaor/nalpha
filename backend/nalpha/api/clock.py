"""Runs the trading cycle from inside the free web server, because GitHub starts scheduled jobs late or not at all.

The free server sleeps after 15 minutes without a visit. Any visit wakes it: the dashboard, or a GitHub start.
From then until 16:45 New York it visits its own address every 10 minutes, so it stays awake for the trading day
only. Free hours are shared by every free Render service of the account (750 a month). This uses about 205 at most.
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
from nalpha.screen import due
from nalpha.trial import waiting

log = logging.getLogger(__name__)
EVERY = 600         # seconds between ticks
RUN = "trading-run"
LONGEST_RUN = 1500  # seconds: a run is stopped before another machine may treat it as dead


def awake_hours(now: datetime) -> bool:
    """From 8:00 New York, so one early visit is enough, until the bot trial has its closing price."""
    local = now.astimezone(ZoneInfo("America/New_York"))
    return local.weekday() < 5 and time(8) <= local.time() < time(16, 45)


def run_all(commands: list[list[str]]) -> None:
    """A separate process gives its memory back when it ends. One after the other, because memory is small."""
    for command in commands:
        try:
            subprocess.run([sys.executable, "-m", "nalpha.cli", *command], timeout=LONGEST_RUN, check=False)
        except subprocess.TimeoutExpired:
            log.warning("%s took too long and was stopped", command[0])


def tick(address: str, now: datetime) -> bool:
    """Returns True if anything was started."""
    if not awake_hours(now):
        return False
    with urllib.request.urlopen(f"{address}/health", timeout=60) as reply:
        reply.read()
    commands = []
    with session() as db:
        if waiting(db, now):  # first, because its time window is short
            commands.append(["trial"])
        if trading_hours(now) and not ran_recently(db, now):
            commands.append(["cycle", "--trigger", "schedule"])
        if due(db, now):
            commands.append(["screener"])
    if not commands or any(t.name == RUN for t in threading.enumerate()):
        return False
    # In its own thread, so a slow run does not stop the visits that keep the server awake.
    threading.Thread(target=run_all, args=(commands,), name=RUN, daemon=True).start()
    return True


def keep_time(address: str, stop: threading.Event) -> None:
    while not stop.wait(EVERY):
        try:
            tick(address, datetime.now(UTC))
        except Exception as error:  # one failed tick must not end the day
            log.warning("Clock tick failed (%s)", type(error).__name__)
