"""Allocator: keeps a calm base of index funds under the option trades.

Once a month it splits the base so that each fund adds about the same risk, and leaves a fund that is below its
200-day average. It never borrows: option risk is always covered by cash.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from nalpha.data.market import Market
from nalpha.domain import Holding, Portfolio, Report
from nalpha.quant import volatility


@dataclass
class FundTrade:
    symbol: str
    shares: int  # + bought, - sold
    price: float
    cost: float  # dollars


class Allocator:
    name = "allocator"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config.get("base")
        self.benchmark = config["benchmark"]

    def update(self, market: Market, portfolio: Portfolio) -> None:
        """Mark to market and collect dividends. Safe to run any number of times a day."""
        for holding in portfolio.holdings.values():
            holding.price = market.spot(holding.symbol) or holding.price
            if market.today > holding.dividends_to:
                paid = market.dividends(holding.symbol, holding.dividends_to) if holding.shares else 0.0
                if paid is not None:  # None means the data is missing, so the next run asks again
                    portfolio.cash += holding.shares * paid
                    holding.dividends_to = market.today

    def due(self, market: Market, portfolio: Portfolio) -> bool:
        if not self.config:
            return False
        done = [portfolio.holdings[s].rebalanced_on for s in self.config["symbols"] if s in portfolio.holdings]
        today = (market.today.year, market.today.month)
        return len(done) < len(self.config["symbols"]) or any((d.year, d.month) != today for d in done)

    def weights(self, market: Market) -> dict[str, float] | None:
        """Share of the base for each fund. Funds in a downtrend get nothing, and their share stays in cash."""
        inverse, rising = {}, {}
        for symbol in self.config["symbols"]:
            bars = market.bars(symbol)
            if bars is None or len(bars) < self.config["trend_days"] or not market.spot(symbol):
                return None
            moves = np.diff(np.log(bars.close[-self.config["volatility_days"] - 1:]))
            inverse[symbol] = 1 / max(float(moves.std()), 1e-6)
            average = float(bars.close[-self.config["trend_days"]:].mean())
            rising[symbol] = not self.config["trend_rule"] or float(bars.close[-1]) > average
        total = sum(inverse.values())
        return {s: value / total if rising[s] else 0.0 for s, value in inverse.items()}

    def rebalance(self, market: Market, portfolio: Portfolio,
                  halted: bool) -> tuple[list[Report], list[FundTrade]]:
        weights = self.weights(market)
        if weights is None:
            return [Report(self.name, "waiting", None, None, ["Prices for the base are missing"])], []
        budget = portfolio.equity * self.config["share_pct"] / 100
        changes = {}
        for symbol, weight in weights.items():
            price = market.spot(symbol) or 0.0
            holding = portfolio.holdings.setdefault(symbol, Holding(symbol, 0, 0.0, price, 0.0, market.today,
                                                                    market.today))
            holding.price = price
            changes[symbol] = int(budget * weight / price) - holding.shares
        reports, trades = [], []
        for symbol, change in sorted(changes.items(), key=lambda c: c[1]):  # sales first, to free the cash
            holding = portfolio.holdings[symbol]
            rate = self.config["cost_pct"] / 100
            if change > 0:
                spare = portfolio.cash - portfolio.risk
                change = 0 if halted else min(change, max(int(spare / (holding.price * (1 + rate))), 0))
            small = abs(change) * holding.price < portfolio.equity * self.config["min_trade_pct"] / 100
            if small and holding.shares + change > 0:
                change = 0
            if change:
                cost = abs(change) * holding.price * rate
                portfolio.cash -= change * holding.price + cost
                if change > 0:
                    holding.cost += change * holding.price + cost
                else:
                    holding.cost *= 1 + change / holding.shares
                holding.shares += change
                trades.append(FundTrade(symbol, change, holding.price, cost))
            bars, benchmark = market.bars(symbol), market.bars(self.benchmark)
            if bars is not None and benchmark is not None:
                holding.beta = volatility.beta(bars.close, benchmark.close)
            holding.rebalanced_on = market.today
            why = (f"Target {weights[symbol] * self.config['share_pct']:.0f}% of the portfolio" if weights[symbol]
                   else f"Below its {self.config['trend_days']}-day average, so its share stays in cash")
            verdict = "bought" if change > 0 else "sold" if change < 0 else "held" if holding.shares else "out"
            reports.append(Report(self.name, verdict, symbol, None, [why], {"shares": holding.shares}))
        return reports, trades
