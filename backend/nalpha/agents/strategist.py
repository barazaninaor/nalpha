"""Strategist: IV rank x direction picks the structure, then real quotes decide if it is worth trading."""
from __future__ import annotations

from datetime import date
from math import sqrt
from typing import Any

from nalpha.broker.fills import net_cash
from nalpha.data.market import Market
from nalpha.data.synthetic import third_friday
from nalpha.domain import CREDIT, Leg, Proposal, Quote, Report
from nalpha.quant import payoff


class NoTrade(Exception):
    """A normal outcome: the reason is recorded."""


class StrategySelector:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def select(self, iv_rank: float, direction: str, iv_hv_ratio: float, identity: str) -> str:
        if forced := self.config.get("force_strategy"):  # backtest experiments only
            return forced
        strategy = self.by_matrix(iv_rank, direction, iv_hv_ratio, identity)
        allowed = self.config.get("only_strategies")  # backtest experiments only
        if allowed and strategy not in allowed:
            raise NoTrade(f"{strategy} is not part of this experiment")
        return strategy

    def by_matrix(self, iv_rank: float, direction: str, iv_hv_ratio: float, identity: str) -> str:
        if iv_rank >= self.config["iv_rank_sell"]:
            if iv_hv_ratio < self.config["min_iv_hv_ratio"]:
                raise NoTrade("IV rank is high, but the symbol already moves more than IV implies")
            if direction == "bullish":
                return "short_put_spread"
            if direction == "bearish":
                return "short_call_spread"
            if identity == "speculative":
                raise NoTrade("Too wild for a neutral trade")
            return "iron_butterfly" if iv_rank >= self.config["iv_rank_aggressive"] else "iron_condor"
        if not self.config["buy_premium"]:
            raise NoTrade("IV rank is too low to sell premium, so hold cash")
        if direction == "bullish":
            return "call_debit_spread"
        if direction == "bearish":
            return "put_debit_spread"
        if iv_rank <= self.config["iv_rank_calendar_max"] and identity != "speculative":
            return "calendar"
        raise NoTrade("No direction, and IV rank suits neither selling nor a calendar")


class ContractBuilder:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["strategist"]
        self.slippage = config["execution"]["slippage"]
        self.commission = config["execution"]["commission_per_contract"]

    def expiration(self, market: Market, symbol: str, window: dict[str, int], start: date | None = None) -> date:
        origin = start or market.today
        options = [d for d in market.expirations(symbol) if window["min"] <= (d - origin).days <= window["max"]]
        if not options:
            raise NoTrade(f"No expiration {window['min']}-{window['max']} days out")
        monthly = [d for d in options if d == third_friday(d.year, d.month)]  # deepest liquidity
        return min(monthly or options, key=lambda d: abs((d - origin).days - window["target"]))

    def tradable(self, quote: Quote) -> bool:
        width = quote.ask - quote.bid
        liquid = (width <= self.config["max_leg_spread_abs"]
                  or width <= self.config["max_leg_spread_pct"] * quote.mid)
        return liquid and (quote.open_interest is None
                           or quote.open_interest >= self.config["min_open_interest"])

    def chain(self, market: Market, symbol: str, expiration: date, right: str) -> list[Quote]:
        quotes = [q for q in market.quotes(symbol, expiration) if q.right == right and self.tradable(q)]
        if len(quotes) < 4:
            raise NoTrade(f"Not enough liquid {'calls' if right == 'C' else 'puts'} for {expiration}")
        return sorted(quotes, key=lambda q: q.strike)

    @staticmethod
    def by_delta(quotes: list[Quote], target: float) -> Quote:
        best = min(quotes, key=lambda q: abs(abs(q.delta) - target))
        if abs(abs(best.delta) - target) > 0.08:
            raise NoTrade(f"No liquid strike near {target * 100:.0f} delta")
        return best

    @staticmethod
    def wing(quotes: list[Quote], short: Quote, width: float) -> Quote:
        """Protective strike about `width` further out of the money than the short strike."""
        side = 1 if short.right == "C" else -1
        further = [q for q in quotes if (q.strike - short.strike) * side > 0]
        if not further:
            raise NoTrade("No liquid strike for the protective leg")
        return min(further, key=lambda q: abs(abs(q.strike - short.strike) - width))

    def legs(self, market: Market, symbol: str, strategy: str, spot: float, iv: float) -> list[tuple[int, Quote]]:
        cfg, delta = self.config, self.config["delta"]
        if strategy == "calendar":
            front = self.expiration(market, symbol, cfg["dte"]["calendar_front"])
            back = self.expiration(market, symbol, cfg["dte"]["calendar_gap"], front)
            near, far = self.chain(market, symbol, front, "C"), self.chain(market, symbol, back, "C")
            shared = {q.strike for q in far}
            candidates = [q for q in near if q.strike in shared]
            if not candidates:
                raise NoTrade("No common strike for a calendar")
            short = min(candidates, key=lambda q: abs(q.strike - spot))
            return [(-1, short), (1, next(q for q in far if q.strike == short.strike))]

        credit = strategy in CREDIT
        expiration = self.expiration(market, symbol, cfg["dte"]["credit" if credit else "debit"])
        expected_move = spot * iv * sqrt((expiration - market.today).days / 365)
        if not credit:
            quotes = self.chain(market, symbol, expiration, "C" if strategy == "call_debit_spread" else "P")
            long, short = self.by_delta(quotes, delta["debit_long"]), self.by_delta(quotes, delta["debit_short"])
            if long.strike == short.strike:
                raise NoTrade("Strikes are too far apart to build the spread")
            return [(1, long), (-1, short)]

        rights = {"short_put_spread": "P", "short_call_spread": "C"}.get(strategy, "PC")
        wing_share = "butterfly_wing_expected_move" if strategy == "iron_butterfly" else "wing_expected_move"
        result = []
        chains = {right: self.chain(market, symbol, expiration, right) for right in rights}
        center = None
        if strategy == "iron_butterfly":
            shared = {q.strike for q in chains["C"]} & {q.strike for q in chains["P"]}
            if not shared:
                raise NoTrade("No common at-the-money strike")
            center = min(shared, key=lambda k: abs(k - spot))
        for quotes in chains.values():
            if center is not None:
                short = next(q for q in quotes if q.strike == center)
            else:
                key = "condor_short" if strategy == "iron_condor" else "spread_short"
                short = self.by_delta(quotes, delta[key])
            result += [(-1, short), (1, self.wing(quotes, short, cfg[wing_share] * expected_move))]
        return result

    def build(self, market: Market, symbol: str, group: str, strategy: str, direction: str, score: float,
              iv_rank: float, beta: float, vol_forecast: float) -> Proposal:
        spot, iv = market.spot(symbol), market.iv(symbol)
        if spot is None or iv is None:
            raise NoTrade("No current price or volatility")
        chosen = self.legs(market, symbol, strategy, spot, iv)
        legs = [Leg(q.right, q.strike, q.expiration, n, q.iv) for n, q in chosen]
        quotes = [q for _, q in chosen]
        net = net_cash(quotes, [leg.quantity for leg in legs], self.slippage)
        if (strategy in CREDIT) != (net > 0):
            raise NoTrade("Quotes do not produce a sensible price")
        max_profit, max_loss = payoff.extremes(legs, net, spot, market.rate)
        if max_profit <= 0 or max_loss <= 0:
            raise NoTrade("Quotes do not produce a sensible risk profile")
        if strategy in CREDIT and net / (net + max_loss) < self.config["min_credit_to_width"]:
            raise NoTrade(f"Credit is only {net / (net + max_loss):.0%} of the width")
        drift = self.config["direction_drift"] * score / 100
        pop, value = payoff.outcome(legs, net, spot, vol_forecast, market.today, market.rate, drift, iv)
        value -= 2 * len(legs) * self.commission / 100
        if value / max_loss < self.config["min_expected_value"]:
            raise NoTrade(f"Expected value is negative after costs ({value / max_loss:+.1%} of risk)")
        return Proposal(symbol, group, strategy, direction, legs, quotes, spot, iv, iv_rank, beta, net,
                        max_profit, max_loss, pop, value, score)


class Strategist:
    name = "strategist"

    def __init__(self, config: dict[str, Any]) -> None:
        self.selector = StrategySelector(config["strategist"])
        self.builder = ContractBuilder(config)

    def review(self, market: Market, symbol: str, group: str, screen: Report, view: Report,
               vol_forecast: float) -> tuple[Report, Proposal | None]:
        strategy = None
        try:
            strategy = self.selector.select(screen.details["iv_rank"], view.verdict,
                                            screen.details["iv_hv_ratio"], view.details["identity"])
            p = self.builder.build(market, symbol, group, strategy, view.verdict, view.score or 0.0,
                                   screen.details["iv_rank"], view.details["beta"], vol_forecast)
        except NoTrade as reason:
            return Report(self.name, "no_trade", symbol, None, [str(reason)], {"strategy": strategy}), None
        return Report(
            self.name, "proposed", symbol, round(p.expected_value / p.max_loss * 100, 2),
            [f"IV rank {p.iv_rank:.0f} and a {p.direction} view call for {strategy.replace('_', ' ')}",
             f"Probability of profit {p.pop:.0%}, expected value {p.expected_value / p.max_loss:+.1%} of risk"],
            {"strategy": strategy, "net": round(p.net, 2), "max_profit": round(p.max_profit, 2),
             "max_loss": round(p.max_loss, 2), "pop": round(p.pop, 3),
             "legs": [{"right": leg.right, "strike": leg.strike, "expiration": leg.expiration.isoformat(),
                       "quantity": leg.quantity} for leg in p.legs]}), p
