"""Risk Manager: sizes trades and holds an absolute veto. Nothing downstream can override it."""
from __future__ import annotations

from typing import Any

from nalpha.domain import CREDIT, MULTIPLIER, Portfolio, Position, Proposal, Report
from nalpha.quant import black_scholes as bs
from nalpha.quant import payoff


def beta_delta(item: Position | Proposal, today: Any, rate: float) -> float:
    """Dollar exposure expressed in the benchmark, for the whole position."""
    total = 0.0
    for leg in item.legs:
        t = max((leg.expiration - today).days, 0) / 365
        total += leg.quantity * bs.delta(leg.right, item.spot, leg.strike, t, leg.iv, rate)
    return total * item.spot * item.beta * MULTIPLIER * item.contracts


class PositionSizer:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def budget_pct(self, strategy: str, iv_rank: float) -> float:
        if strategy not in CREDIT:
            return self.config["debit_risk_pct"]
        low, high = self.config["credit_risk_min_pct"], self.config["credit_risk_max_pct"]
        return low + (high - low) * min(max((iv_rank - 50) / 50, 0), 1)


class ExposureGuard:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def room(self, portfolio: Portfolio, group: str, strategy: str) -> dict[str, float]:
        """Dollars of additional risk each limit still allows."""
        in_group = sum(p.risk for p in portfolio.positions if p.group == group)
        room = {
            "Total capital at risk": self.config["max_total_risk_pct"] / 100 * portfolio.equity - portfolio.risk,
            "Group capital at risk": self.config["max_group_risk_pct"] / 100 * portfolio.equity - in_group,
        }
        limit = self.config.get("max_bought_risk_pct")
        if strategy not in CREDIT and limit is not None:
            bought = sum(p.risk for p in portfolio.positions if p.strategy not in CREDIT)
            room["Risk in bought premium"] = limit / 100 * portfolio.equity - bought
        return room


class StressTester:
    def __init__(self, config: dict[str, Any]) -> None:
        self.scenarios = config["stress_scenarios"]

    def worst(self, items: list[Position | Proposal], today: Any, rate: float, base: float = 0.0) -> float:
        """Largest dollar loss over all scenarios, as a positive number."""
        worst = 0.0
        for move, iv_change in self.scenarios:
            change = base * move
            for item in items:
                shocked = item.spot * max(1 + move * item.beta, 0.05)
                before = payoff.value_at(item.legs, item.spot, today, rate)
                after = payoff.value_at(item.legs, shocked, today, rate, iv_change)
                change += (after - before) * MULTIPLIER * item.contracts
            worst = max(worst, -change)
        return worst


class CircuitBreaker:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def problem(self, portfolio: Portfolio) -> str | None:
        if portfolio.halted:
            return "Trading is halted by the owner"
        if portfolio.drawdown_pct >= self.config["max_drawdown_pct"]:
            return f"Drawdown of {portfolio.drawdown_pct:.1f}% stops new entries"
        return None


class RiskManager:
    name = "risk_manager"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["risk"]
        self.sizer, self.exposure = PositionSizer(self.config), ExposureGuard(self.config)
        self.stress, self.breaker = StressTester(self.config), CircuitBreaker(self.config)

    def entries_blocked(self, portfolio: Portfolio, opened_today: int) -> str | None:
        if problem := self.breaker.problem(portfolio):
            return problem
        if opened_today >= self.config["max_new_positions_per_day"]:
            return f"Daily limit of {self.config['max_new_positions_per_day']} new positions reached"
        if portfolio.risk >= self.config["max_total_risk_pct"] / 100 * portfolio.equity * 0.98:
            return "Capital at risk is at its limit"
        return None

    def review(self, proposal: Proposal, portfolio: Portfolio, today: Any, rate: float) -> Report:
        """Sets proposal.contracts. Zero means vetoed."""
        proposal.contracts = 0

        def veto(reason: str) -> Report:
            proposal.contracts = 0
            return Report(self.name, "vetoed", proposal.symbol, None, [reason])

        if any(p.symbol == proposal.symbol for p in portfolio.positions):
            return veto("There is already a position in this symbol")
        equity = portfolio.equity
        pct = self.sizer.budget_pct(proposal.strategy, proposal.iv_rank)
        limits = {"Risk budget for one trade": equity * pct / 100,
                  **self.exposure.room(portfolio, proposal.group, proposal.strategy)}
        tightest = min(limits, key=lambda k: limits[k])
        contracts = int(max(limits[tightest], 0) // proposal.risk_per_contract)
        if contracts < 1:
            return veto(f"{tightest}: one contract risks ${proposal.risk_per_contract:,.0f}, "
                        f"${max(limits[tightest], 0):,.0f} available")

        before = sum(beta_delta(p, today, rate) for p in portfolio.positions)
        delta_limit = self.config["max_beta_delta_pct"] / 100 * equity
        stress_limit = self.config["max_stress_loss_pct"] / 100 * equity
        reason = ""
        while contracts >= 1:
            proposal.contracts = contracts
            after = before + beta_delta(proposal, today, rate)
            loss = self.stress.worst([*portfolio.positions, proposal], today, rate, portfolio.base_exposure)
            if abs(after) > delta_limit and abs(after) > abs(before):
                reason = f"Would push market exposure to {after / equity:+.0%} of equity"
            elif loss > stress_limit:
                reason = f"Stress test loss would be {loss / equity:.0%} of equity"
            else:
                risk = proposal.risk_per_contract * contracts
                return Report(self.name, "approved", proposal.symbol, round(risk / equity * 100, 2),
                              [f"{contracts} contract(s), risking ${risk:,.0f} ({risk / equity:.1%} of equity)",
                               f"Worst stress scenario for the portfolio: -{loss / equity:.1%}"],
                              {"contracts": contracts, "risk": round(risk, 2),
                               "beta_delta_pct": round(after / equity * 100, 1),
                               "stress_loss_pct": round(loss / equity * 100, 1)})
            contracts //= 2
        return veto(reason)
