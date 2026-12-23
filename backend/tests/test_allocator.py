"""The base of index funds."""
from datetime import date, timedelta

import numpy as np
import pytest

from nalpha import service
from nalpha.agents.allocator import Allocator
from nalpha.broker.simulator import SimulatorBroker
from nalpha.config import strategy
from nalpha.db import HoldingRow, OrderRow
from nalpha.domain import Portfolio
from tests.test_service import db  # noqa: F401

RISING, FALLING = np.linspace(100, 200, 700), np.linspace(200, 100, 700)


@pytest.fixture
def current():
    return strategy()


def noisy(path, size):
    return path * (1 + size * np.sin(np.arange(len(path)) * 2.5))


def test_calm_funds_get_more_and_falling_funds_nothing(current, make_market):
    market = make_market({"SPY": noisy(RISING, 0.02), "GLD": noisy(RISING, 0.005), "TLT": noisy(FALLING, 0.005)})
    weights = Allocator(current).weights(market)
    assert weights["GLD"] > 2 * weights["SPY"] > 0 and weights["TLT"] == 0 and sum(weights.values()) < 1


def test_base_never_borrows_and_conserves_money(current, make_market):
    market, portfolio = make_market({s: RISING for s in ("SPY", "TLT", "GLD")}), Portfolio(100_000, 100_000)
    allocator = Allocator(current)
    assert allocator.due(market, portfolio)
    _, trades = allocator.rebalance(market, portfolio, halted=False)
    assert portfolio.equity == pytest.approx(100_000 - sum(t.cost for t in trades))
    assert 0.75 < portfolio.base_value / portfolio.equity <= 0.80 and portfolio.cash > 0
    assert not allocator.due(market, portfolio)
    market.today += timedelta(days=31)
    assert allocator.due(market, portfolio)


def test_a_halt_blocks_buying_but_not_selling(current, make_market):
    portfolio, allocator = Portfolio(100_000, 100_000), Allocator(current)
    up = make_market({s: RISING for s in ("SPY", "TLT", "GLD")})
    allocator.rebalance(up, portfolio, halted=True)
    assert portfolio.base_value == 0
    allocator.rebalance(up, portfolio, halted=False)
    allocator.rebalance(make_market({s: FALLING for s in ("SPY", "TLT", "GLD")}), portfolio, halted=True)
    assert portfolio.base_value == 0 and portfolio.cash > 0


def test_dividends_are_paid_once_and_retried_when_missing(current, make_market):
    market, portfolio = make_market({s: RISING for s in ("SPY", "TLT", "GLD")}), Portfolio(100_000, 100_000)
    allocator = Allocator(current)
    allocator.rebalance(market, portfolio, halted=False)
    shares, cash = sum(h.shares for h in portfolio.holdings.values()), portfolio.cash
    market.today, market.spot = date(2026, 6, 15), lambda symbol: 200.0
    market.dividends = lambda symbol, after: None
    allocator.update(market, portfolio)
    assert portfolio.cash == cash
    market.dividends = lambda symbol, after: 0.5
    for _ in range(3):
        allocator.update(market, portfolio)
    assert portfolio.cash == pytest.approx(cash + shares * 0.5)


def test_base_is_saved_reloaded_and_only_simulated(db, current, make_market):  # noqa: F811
    market = make_market({s: RISING for s in ("SPY", "TLT", "GLD")})
    real = SimulatorBroker(current)
    real.name = "ibkr_paper"
    service.run_cycle(db, "manual", market, real)
    assert db.query(HoldingRow).count() == 0
    for _ in range(2):
        service.run_cycle(db, "manual", market, SimulatorBroker(current))
    portfolio = service.load_portfolio(db)
    assert len(portfolio.holdings) == 3 and portfolio.base_value > 0
    assert db.query(OrderRow).filter(OrderRow.kind == "buy").count() == 3
