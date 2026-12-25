"""Command line: python -m nalpha.cli <command>"""
from __future__ import annotations

import argparse
import getpass
import logging
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nalpha.config import strategy
from nalpha.db import BacktestRun, Cycle, IvHistory, User, create_tables, session

RUN_EVERY = timedelta(minutes=25)  # GitHub asks every 10 minutes, so this gives a run about every 30


def init_db(_: argparse.Namespace) -> None:
    create_tables()
    print("Tables are ready")


def read_password(prompt: str) -> str:
    """Like getpass, but shows a * per character on Windows, so typing does not look frozen."""
    if sys.platform != "win32" or not sys.stdin.isatty():
        return getpass.getpass(prompt)
    import msvcrt
    print(prompt, end="", flush=True)
    typed = ""
    while (key := msvcrt.getwch()) not in "\r\n":
        if key == "\x03":
            raise KeyboardInterrupt
        if key in "\x00\xe0":  # arrow and function keys send a second code
            msvcrt.getwch()
        elif key == "\b":
            if typed:
                typed = typed[:-1]
                print("\b \b", end="", flush=True)
        elif key.isprintable():
            typed += key
            print("*", end="", flush=True)
    print()
    return typed


def set_login(args: argparse.Namespace) -> None:
    """The system has exactly one login. Running this again replaces it."""
    from nalpha.api.auth import hash_password
    password = read_password("Password (at least 9 characters): ")
    if password != read_password("Repeat password: "):
        sys.exit("The passwords do not match")
    try:
        hashed = hash_password(password)
    except ValueError as error:
        sys.exit(str(error))
    with session() as db:
        db.execute(delete(User))
        db.add(User(username=args.email.strip().lower(), password_hash=hashed))
        db.commit()
    print("Saved. This is now the only login")


def trading_hours(now: datetime) -> bool:
    """New York hours, whatever the season. Holidays are caught later by the market state."""
    local = now.astimezone(ZoneInfo("America/New_York"))
    return local.weekday() < 5 and time(9, 35) <= local.time() < time(16)


def ran_recently(db: Session, now: datetime) -> bool:
    """A failed run does not count, so the next start tries again."""
    return db.scalar(select(Cycle.id).where(Cycle.status == "done", Cycle.started_at > now - RUN_EVERY)
                     .limit(1)) is not None


def cycle(args: argparse.Namespace) -> None:
    if args.trigger == "schedule" and not trading_hours(datetime.now(UTC)):
        print("Outside New York trading hours, nothing to do")
        return
    from nalpha.service import CycleBusy, run_cycle
    with session() as db:
        if args.trigger == "schedule" and ran_recently(db, datetime.now(UTC)):
            print("The last run was less than 25 minutes ago, nothing to do")
            return
        try:
            done = run_cycle(db, args.trigger)
        except CycleBusy as error:
            sys.exit(str(error))
    # GitHub Actions logs are public: print the state only, never holdings or amounts.
    print(f"Cycle {done.id} finished. Market open: {done.market_open}")


def trial(_: argparse.Namespace) -> None:
    from nalpha.trial import run
    with session() as db:
        print(f"Bot trial: {run(db)}")


def screener(args: argparse.Namespace) -> None:
    from nalpha import screen
    now = datetime.now(UTC)
    with session() as db:
        if args.measure and (args.now or trading_hours(now)):
            print(f"Measured {screen.measure(db, now)} symbols")
        elif not args.now and not screen.due(db, now):
            print("Prices are fresh or the market is closed, nothing to do")
            return
        try:
            print(f"New prices for {screen.refresh(db, now)} symbols")
        except Exception as error:  # Yahoo sometimes refuses, and the next start tries again
            print(f"No new prices ({type(error).__name__})")


def live(_: argparse.Namespace) -> None:
    from nalpha.live import run
    logging.getLogger("nalpha").setLevel(logging.INFO)
    run()


def backfill_iv(_: argparse.Namespace) -> None:
    from nalpha.data.ibkr_data import fetch_iv_history
    from nalpha.service import store_iv
    values = fetch_iv_history(list(strategy()["universe"]))
    with session() as db:
        print(f"Added {store_iv(db, values, 'ibkr')} daily values")
        db.commit()


def option_volume(args: argparse.Namespace) -> None:
    """Shows how actively options trade, to review the universe a few times a year."""
    from nalpha.data.liquidity import measure_all
    for m in measure_all(args.symbols or list(strategy()["universe"]), date.today()):
        print(f"{m['symbol']:6} {m['option_volume']:>12,} contracts  spread {m['spread_pct']}%  ${m['price']}")


def _experiment(job: tuple[str, dict[str, Any], Any, Any, Any, date, date]) -> tuple[str, dict[str, Any]]:
    from nalpha.backtest import run
    name, config, bars, ivs, earnings, start, end = job
    return name, run(config, bars, ivs, earnings, start, end)


def backtest(args: argparse.Namespace) -> None:
    import yfinance as yf

    from nalpha.backtest import experiments
    from nalpha.data.yahoo import download_bars
    config = strategy()
    universe = config["universe"]
    ivs: dict[str, dict[date, float]] = {}
    with session() as db:
        for symbol, day, iv in db.execute(select(IvHistory.symbol, IvHistory.day, IvHistory.iv)):
            ivs.setdefault(symbol, {})[day] = iv
    bars = download_bars(list(universe), "7y", date.today())
    earnings = {}
    for symbol in (s for s, info in universe.items() if info["kind"] == "stock"):
        dates = yf.Ticker(symbol).get_earnings_dates(limit=28)
        earnings[symbol] = sorted({d.date() for d in dates.index}) if dates is not None else []
    variants = experiments(config)
    jobs = [(name, variant, bars, ivs, earnings, args.start, args.end) for name, variant in variants.items()]
    with ProcessPoolExecutor(args.workers) as pool, session() as db:
        for name, results in pool.map(_experiment, jobs):
            db.execute(delete(BacktestRun).where(BacktestRun.name == name))
            db.add(BacktestRun(name=name, config=variants[name], results=results))
            db.commit()
            m = results["metrics"]
            print(f"{name:28} return {m['total_return_pct']:7}%  drawdown {m['max_drawdown_pct']:5}%")


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    parser = argparse.ArgumentParser(prog="nalpha")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("init-db", help="create missing tables").set_defaults(run=init_db)
    user = commands.add_parser("set-login", help="set the one login, replacing any previous one")
    user.add_argument("email")
    user.set_defaults(run=set_login)
    one = commands.add_parser("cycle", help="run one trading cycle")
    one.add_argument("--trigger", default="manual", choices=["manual", "schedule"])
    one.set_defaults(run=cycle)
    commands.add_parser("trial", help="open or settle today's trade of the bot trial, if it is time").set_defaults(
        run=trial)
    page = commands.add_parser("screener", help="bring new prices to the Screener page")
    page.add_argument("--measure", action="store_true", help="also measure a group of symbols")
    page.add_argument("--now", action="store_true", help="run even if the market is closed")
    page.set_defaults(run=screener)
    feed = commands.add_parser("live", help="feed the Screener from TWS on this computer (read-only)")
    feed.set_defaults(run=live)
    fill = commands.add_parser("backfill-iv", help="load 5 years of IV from TWS (read-only)")
    fill.set_defaults(run=backfill_iv)
    volume = commands.add_parser("option-volume", help="measure option volume, for all or the named symbols")
    volume.add_argument("symbols", nargs="*")
    volume.set_defaults(run=option_volume)
    test = commands.add_parser("backtest", help="run every experiment and store the results")
    test.add_argument("--start", type=date.fromisoformat, default=date(2023, 1, 3))
    test.add_argument("--end", type=date.fromisoformat, default=date.today())
    test.add_argument("--workers", type=int, default=4)
    test.set_defaults(run=backtest)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
