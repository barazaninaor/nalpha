"""Database schema and sessions. The reasoning behind each table is in docs/DATABASE.md."""
from __future__ import annotations

from datetime import UTC, date, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Numeric,
    String,
    create_engine,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from nalpha.config import database_url

Json = JSON().with_variant(JSONB(), "postgresql")
Money = Numeric(16, 2, asdecimal=False)
Price = Numeric(14, 4, asdecimal=False)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: Json, list[Any]: Json, datetime: DateTime(timezone=True)}


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SystemState(Base):
    __tablename__ = "system_state"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    starting_cash: Mapped[float] = mapped_column(Money)
    cash: Mapped[float] = mapped_column(Money)
    peak_equity: Mapped[float] = mapped_column(Money)
    halted: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class IvHistory(Base):
    __tablename__ = "iv_history"
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    iv: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(12))  # ibkr or chain


class OptionPrices(Base):
    """Real quotes of one expiration at the last run of a day, for checking the backtest's modelled prices."""
    __tablename__ = "option_prices"
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    expiration: Mapped[date] = mapped_column(Date, primary_key=True)
    taken_at: Mapped[datetime]
    spot: Mapped[float] = mapped_column(Price)
    quotes: Mapped[list[Any]]  # [right, strike, bid, ask, iv]


class Cycle(Base):
    __tablename__ = "cycles"
    __table_args__ = (Index("one_running_cycle", "status", unique=True,
                            postgresql_where=text("status = 'running'"),
                            sqlite_where=text("status = 'running'")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(12))  # running, done, failed
    trigger: Mapped[str] = mapped_column(String(12))  # schedule, manual, api
    broker: Mapped[str] = mapped_column(String(12))
    market_open: Mapped[bool | None] = mapped_column(Boolean)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    reports: Mapped[list[AgentReport]] = relationship(back_populates="cycle", order_by="AgentReport.id")


class AgentReport(Base):
    __tablename__ = "agent_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("cycles.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(24))
    symbol: Mapped[str | None] = mapped_column(String(12), index=True)
    verdict: Mapped[str] = mapped_column(String(24))
    score: Mapped[float | None] = mapped_column(Float)
    reasons: Mapped[list[Any]] = mapped_column(default=list)
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    cycle: Mapped[Cycle] = relationship(back_populates="reports")


class PositionRow(Base):
    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(12), index=True)
    group: Mapped[str] = mapped_column("correlation_group", String(24))
    strategy: Mapped[str] = mapped_column(String(24))
    direction: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(8), index=True)  # open, closed
    contracts: Mapped[int]
    opened_on: Mapped[date] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    open_cash: Mapped[float] = mapped_column(Price)
    max_profit: Mapped[float] = mapped_column(Price)
    max_loss: Mapped[float] = mapped_column(Price)
    pop: Mapped[float] = mapped_column(Float)
    entry_spot: Mapped[float] = mapped_column(Price)
    entry_iv: Mapped[float] = mapped_column(Float)
    entry_iv_rank: Mapped[float] = mapped_column(Float)
    beta: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    commissions: Mapped[float] = mapped_column(Money)
    rolls: Mapped[int]
    mark: Mapped[float] = mapped_column(Price)
    spot: Mapped[float] = mapped_column(Price)
    realized_pnl: Mapped[float | None] = mapped_column(Money)
    exit_reason: Mapped[str | None] = mapped_column(String(200))
    legs: Mapped[list[PositionLeg]] = relationship(cascade="all, delete-orphan", order_by="PositionLeg.id")


class PositionLeg(Base):
    __tablename__ = "position_legs"
    id: Mapped[int] = mapped_column(primary_key=True)
    position_id: Mapped[int] = mapped_column(ForeignKey("positions.id", ondelete="CASCADE"), index=True)
    right: Mapped[str] = mapped_column("option_right", String(1))
    strike: Mapped[float] = mapped_column(Price)
    expiration: Mapped[date] = mapped_column(Date)
    quantity: Mapped[int]
    iv: Mapped[float] = mapped_column(Float)


class OrderRow(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("cycles.id"), index=True)
    position_id: Mapped[int | None] = mapped_column(ForeignKey("positions.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(12))
    kind: Mapped[str] = mapped_column(String(8))  # open, close, roll, settle, or buy and sell for funds
    status: Mapped[str] = mapped_column(String(12))  # filled, not_filled
    contracts: Mapped[int]
    net: Mapped[float] = mapped_column(Price)
    commission: Mapped[float] = mapped_column(Money)
    legs: Mapped[list[Any]]
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class HoldingRow(Base):
    __tablename__ = "holdings"
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    shares: Mapped[int]
    cost: Mapped[float] = mapped_column(Money)
    price: Mapped[float] = mapped_column(Price)
    beta: Mapped[float] = mapped_column(Float)
    rebalanced_on: Mapped[date] = mapped_column(Date)
    dividends_to: Mapped[date] = mapped_column(Date)


class EquitySnapshot(Base):
    __tablename__ = "equity_snapshots"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    equity: Mapped[float] = mapped_column(Money)
    cash: Mapped[float] = mapped_column(Money)
    risk: Mapped[float] = mapped_column(Money)
    benchmark: Mapped[float | None] = mapped_column(Price)
    delta: Mapped[float] = mapped_column(Money)  # beta-weighted dollars
    theta: Mapped[float] = mapped_column(Money)
    vega: Mapped[float] = mapped_column(Money)


class TrialTrade(Base):
    """One decision a day of the separate bot trial. It is not part of the portfolio."""
    __tablename__ = "trial_trades"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(8), index=True)  # open, closed, skipped
    decided_at: Mapped[datetime]
    reason: Mapped[str | None] = mapped_column(String(100))  # why the day was skipped
    spot: Mapped[float] = mapped_column(Price)
    vix: Mapped[float] = mapped_column(Float)
    credit: Mapped[float] = mapped_column(Price)  # per share, after slippage when traded
    fees: Mapped[float | None] = mapped_column(Money)
    risk: Mapped[float | None] = mapped_column(Money)
    legs: Mapped[list[Any]]
    close: Mapped[float | None] = mapped_column(Price)
    pnl: Mapped[float | None] = mapped_column(Money)


class ScreenerRow(Base):
    """One symbol of the Screener page, for the owner's own decisions. The bot does not read it."""
    __tablename__ = "screener_rows"
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    measured_on: Mapped[date | None] = mapped_column(Date)  # last day of the slow measurements
    priced_at: Mapped[datetime | None]
    source: Mapped[str] = mapped_column(String(12))  # yahoo or ibkr
    daily: Mapped[dict[str, Any]]  # closes, technical rules, option liquidity, IV and dates
    quote: Mapped[dict[str, Any]]  # the newest price
    row: Mapped[dict[str, Any]]    # what the page shows, built from the two above


class FeedRow(Base):
    """Messages between the site and TWS on the owner's computer: the account, and quotes for the Calculator."""
    __tablename__ = "feed_rows"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    asked_at: Mapped[datetime | None]
    answered_at: Mapped[datetime | None]
    data: Mapped[dict[str, Any]]


class OrderTicket(Base):
    """An order the owner approved on the site. Its price is received for a share, or paid if negative."""
    __tablename__ = "order_tickets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(12))
    cancel: Mapped[bool]  # the owner asked to cancel it
    filled: Mapped[int]
    price: Mapped[float | None]
    message: Mapped[str | None] = mapped_column(String(300))
    data: Mapped[dict[str, Any]]


class ExecutionRow(Base):
    """One fill in the owner's IBKR account, copied from TWS while it is open."""
    __tablename__ = "executions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # without the revision number at its end
    order_id: Mapped[str] = mapped_column(String(24), index=True)  # permanent number of the order in TWS
    ref: Mapped[str] = mapped_column(String(64))                   # id of the order ticket, if the site sent it
    at: Mapped[datetime]
    symbol: Mapped[str] = mapped_column(String(12), index=True)
    right: Mapped[str] = mapped_column(String(1))                  # C, P, or empty for shares
    strike: Mapped[float] = mapped_column(Price)
    expiration: Mapped[date | None] = mapped_column(Date)
    multiplier: Mapped[int]
    quantity: Mapped[int]                                          # positive when bought
    price: Mapped[float] = mapped_column(Price)
    fee: Mapped[float] = mapped_column(Money)
    realized: Mapped[float] = mapped_column(Money)                  # IBKR's result, only on a closing fill


class JournalRow(Base):
    """A trade the owner wrote down, by hand or from a picture. It sends nothing."""
    __tablename__ = "journal"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(String(12))  # screenshot or manual
    data: Mapped[dict[str, Any]]


class NoteRow(Base):
    """What the owner wrote about one transaction, from any source."""
    __tablename__ = "trade_notes"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    text: Mapped[str] = mapped_column(String(2000))
    updated_at: Mapped[datetime]


class Watchlist(Base):
    """A named list of symbols the owner follows."""
    __tablename__ = "watchlists"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    place: Mapped[int]


class WatchItem(Base):
    """One symbol in a list: why it is there, and the number the owner waits for."""
    __tablename__ = "watch_items"
    list_id: Mapped[str] = mapped_column(ForeignKey("watchlists.id"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(12), primary_key=True)
    note: Mapped[str] = mapped_column(String(300))
    trigger: Mapped[dict[str, Any] | None]  # metric, side and value
    added_on: Mapped[date] = mapped_column(Date)


class OwnerSnapshot(Base):
    """The owner's IBKR account at the end of a day on which TWS was connected."""
    __tablename__ = "owner_snapshots"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    size: Mapped[float] = mapped_column(Money)
    cash: Mapped[float] = mapped_column(Money)
    at_risk: Mapped[float] = mapped_column(Money)
    benchmark: Mapped[float | None] = mapped_column(Price)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    config: Mapped[dict[str, Any]]
    results: Mapped[dict[str, Any]]


@lru_cache
def engine() -> Engine:
    return create_engine(database_url(), pool_pre_ping=True, pool_size=3, max_overflow=2)


def session() -> Session:
    return Session(engine(), expire_on_commit=False)


def create_tables() -> None:
    Base.metadata.create_all(engine())
