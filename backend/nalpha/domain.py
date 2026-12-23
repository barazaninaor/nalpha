"""Shared vocabulary of the agents.

Sign convention: leg quantity is + long, - short. Cash is + received, - paid.
Prices are per share; one contract covers 100 shares.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

MULTIPLIER = 100

CREDIT = {"short_put_spread", "short_call_spread", "iron_condor", "iron_butterfly"}
DEBIT = {"call_debit_spread", "put_debit_spread"}
STRATEGIES = CREDIT | DEBIT | {"calendar"}


@dataclass(frozen=True)
class Quote:
    strike: float
    right: str  # "C" or "P"
    expiration: date
    bid: float
    ask: float
    iv: float
    delta: float
    open_interest: int | None = None

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2


@dataclass
class Leg:
    right: str
    strike: float
    expiration: date
    quantity: int  # per unit of the strategy
    iv: float = 0.0


@dataclass
class Report:
    """What an agent says about one subject. Stored as one agent_reports row."""
    agent: str
    verdict: str
    subject: str | None = None
    score: float | None = None
    reasons: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Proposal:
    symbol: str
    group: str
    strategy: str
    direction: str
    legs: list[Leg]
    quotes: list[Quote]
    spot: float
    iv: float
    iv_rank: float
    beta: float
    net: float          # expected opening cash per share after slippage
    max_profit: float   # per share
    max_loss: float     # per share, positive
    pop: float
    expected_value: float  # per share, after costs
    score: float
    contracts: int = 0

    @property
    def risk_per_contract(self) -> float:
        return self.max_loss * MULTIPLIER


@dataclass
class Position:
    symbol: str
    group: str
    strategy: str
    direction: str
    legs: list[Leg]
    contracts: int
    opened_on: date
    open_cash: float      # per share, cumulative over rolls
    max_profit: float
    max_loss: float
    pop: float
    entry_spot: float
    entry_iv: float
    entry_iv_rank: float
    beta: float
    score: float = 0.0
    commissions: float = 0.0
    rolls: int = 0
    mark: float = 0.0     # current value per share of the legs held
    spot: float = 0.0
    status: str = "open"
    closed_on: date | None = None
    exit_reason: str | None = None
    realized_pnl: float | None = None
    id: int | None = None

    @property
    def expiration(self) -> date:
        return min(leg.expiration for leg in self.legs)

    @property
    def risk(self) -> float:
        return max(self.max_loss, 0.0) * MULTIPLIER * self.contracts

    @property
    def market_value(self) -> float:
        return self.mark * MULTIPLIER * self.contracts

    @property
    def unrealized_pnl(self) -> float:
        return (self.open_cash + self.mark) * MULTIPLIER * self.contracts - self.commissions


@dataclass
class Holding:
    """Shares of an index fund in the base."""
    symbol: str
    shares: int
    cost: float           # dollars paid for the shares held
    price: float
    beta: float
    rebalanced_on: date
    dividends_to: date    # dividends up to this day are already in cash

    @property
    def value(self) -> float:
        return self.shares * self.price


@dataclass
class Portfolio:
    cash: float
    peak_equity: float
    positions: list[Position] = field(default_factory=list)
    halted: bool = False
    holdings: dict[str, Holding] = field(default_factory=dict)

    @property
    def equity(self) -> float:
        return self.cash + self.base_value + sum(p.market_value for p in self.positions)

    @property
    def base_value(self) -> float:
        return sum(h.value for h in self.holdings.values())

    @property
    def base_exposure(self) -> float:
        """The base in market terms. A negative beta is not trusted to protect in a crash."""
        return sum(h.value * max(h.beta, 0.0) for h in self.holdings.values())

    @property
    def risk(self) -> float:
        return sum(p.risk for p in self.positions)

    @property
    def drawdown_pct(self) -> float:
        return max(0.0, (1 - self.equity / self.peak_equity) * 100) if self.peak_equity > 0 else 0.0
