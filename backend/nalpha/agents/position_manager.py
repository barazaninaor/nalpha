"""Position Manager: decides hold, close or roll for every open trade, by rule.

Every position has a take profit and a stop loss, checked on every run. The stop is the owner's choice.
Option Alpha trades without one, so the backtest also reports the system without stops.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from nalpha.broker.fills import net_cash
from nalpha.data.market import Market
from nalpha.domain import CREDIT, DEBIT, Leg, Position, Quote
from nalpha.quant import payoff


@dataclass
class Action:
    kind: str  # hold, close, settle, roll
    reason: str
    quotes: list[Quote]
    quantities: list[int]
    new_legs: list[Leg] | None = None


class PositionManager:
    name = "position_manager"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["management"]
        self.condor_delta = config["strategist"]["delta"]["condor_short"]
        self.slippage = config["execution"]["slippage"]

    def mark(self, market: Market, position: Position) -> list[Quote] | None:
        """Update spot and value. Returns quotes, or None if any leg has no market."""
        position.spot = market.spot(position.symbol) or position.spot
        quotes = [market.quote(position.symbol, leg.right, leg.strike, leg.expiration) for leg in position.legs]
        if any(q is None for q in quotes):
            position.mark = payoff.value_at(position.legs, position.spot, market.today, market.rate)
            return None
        for leg, quote in zip(position.legs, quotes, strict=True):
            leg.iv = quote.iv or leg.iv
        position.mark = sum(leg.quantity * q.mid for leg, q in zip(position.legs, quotes, strict=True))
        return quotes

    def target(self, position: Position) -> float | None:
        """Profit per share that closes the trade. None means it is held until another rule closes it."""
        base = position.max_loss if position.strategy == "calendar" else position.max_profit
        share = self.config["take_profit"][position.strategy]
        return base * share if share else None

    def stop(self, position: Position) -> float | None:
        """Loss per share, positive, that closes the trade. None means no stop."""
        share = self.config["stop_loss"]
        return position.max_loss * share if share else None

    def review(self, market: Market, position: Position, direction: str | None) -> Action:
        quotes = self.mark(market, position)
        closing = [-leg.quantity for leg in position.legs]
        days_left = (position.expiration - market.today).days
        if days_left <= 0:
            return Action("settle", "Expired: settled at intrinsic value", [], closing)
        if quotes is None:
            return Action("hold", "A leg has no quote: valued by model, not traded", [], [])

        profit = position.open_cash + net_cash(quotes, closing, self.slippage)
        target = self.target(position)
        if target is not None and profit >= target:
            return Action("close", f"Profit target reached ({profit / position.max_profit:.0%} of maximum)",
                          quotes, closing)
        # Judged at the mid price: a wide bid-ask spread is not a loss.
        stop = self.stop(position)
        loss = -(position.open_cash + position.mark)
        if stop is not None and loss >= stop:
            return Action("close", f"Stop loss reached ({loss / position.max_loss:.0%} of maximum loss)",
                          quotes, closing)
        limit = self.config.get("exit_short_delta")
        tested = max((abs(q.delta) for leg, q in zip(position.legs, quotes, strict=True) if leg.quantity < 0),
                     default=0.0)
        if limit and position.strategy in CREDIT and tested >= limit:
            return Action("close", f"The sold option reached {tested * 100:.0f} delta", quotes, closing)
        if days_left <= self.config["exit_dte"]:
            return Action("close", f"Time exit with {days_left} days left", quotes, closing)
        ex_dividend = market.events(position.symbol).ex_dividend
        if ex_dividend and ex_dividend <= market.today + timedelta(days=3) and any(
                leg.right == "C" and leg.quantity < 0 and leg.strike < position.spot for leg in position.legs):
            return Action("close", f"Early assignment risk before the {ex_dividend} dividend", quotes, closing)
        against = {"bullish": "bearish", "bearish": "bullish"}.get(position.direction)
        if self.config["exit_debit_on_reversal"] and position.strategy in DEBIT and direction == against:
            return Action("close", f"The analyst has turned {direction}", quotes, closing)
        if position.strategy == "iron_condor" and days_left >= self.config["roll_min_dte"] \
                and position.rolls < self.config["max_rolls"]:
            if roll := self.roll(market, position, quotes):
                return roll
        progress = f"{profit / position.max_profit:.0%} of the maximum profit"
        return Action("hold", f"{progress}, {days_left} days left", quotes, [])

    def roll(self, market: Market, position: Position, quotes: list[Quote]) -> Action | None:
        """Move the untested side closer for a net credit. The losing side is never moved."""
        shorts = {leg.right: (leg, q) for leg, q in zip(position.legs, quotes, strict=True) if leg.quantity < 0}
        tested = max(shorts, key=lambda r: abs(shorts[r][1].delta))
        if abs(shorts[tested][1].delta) < self.config["roll_tested_delta"]:
            return None
        side = "P" if tested == "C" else "C"
        old = [(leg, q) for leg, q in zip(position.legs, quotes, strict=True) if leg.right == side]
        old_short = shorts[side][0]
        width = abs(next(leg.strike for leg, _ in old if leg.quantity > 0) - old_short.strike)
        inward = 1 if side == "P" else -1
        limit = shorts[tested][0].strike
        candidates = [q for q in market.quotes(position.symbol, position.expiration) if q.right == side
                      and (q.strike - old_short.strike) * inward > 0 and (limit - q.strike) * inward > 0]
        if not candidates:
            return None
        short = min(candidates, key=lambda q: abs(abs(q.delta) - self.condor_delta))
        long = market.quote(position.symbol, side, short.strike - inward * width, position.expiration)
        if long is None or abs(abs(short.delta) - self.condor_delta) > 0.08:
            return None
        trade = [*(q for _, q in old), short, long]
        quantities = [*(-leg.quantity for leg, _ in old), -1, 1]
        if net_cash(trade, quantities, self.slippage) <= 0:
            return None
        legs = [leg for leg in position.legs if leg.right != side]
        legs += [Leg(side, short.strike, short.expiration, -1, short.iv),
                 Leg(side, long.strike, long.expiration, 1, long.iv)]
        name = "put" if side == "P" else "call"
        return Action("roll", f"The other side is under pressure: roll the {name} spread closer for a credit",
                      trade, quantities, legs)
