"""Portfolio Manager: runs the daily cycle. Live trading and backtests both call `run`."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from nalpha.agents.allocator import Allocator, FundTrade
from nalpha.agents.analyst import Analyst
from nalpha.agents.position_manager import Action, PositionManager
from nalpha.agents.regime import MarketRegime
from nalpha.agents.risk import RiskManager
from nalpha.agents.screener import Screener
from nalpha.agents.strategist import Strategist
from nalpha.agents.technical import TechnicalAnalyst
from nalpha.broker.simulator import Broker, Fill
from nalpha.data.market import Bars, Market
from nalpha.domain import CREDIT, MULTIPLIER, Portfolio, Position, Proposal, Quote, Report
from nalpha.quant import payoff, volatility


def below_average(bars: Bars | None, days: int = 200) -> bool:
    return bars is not None and len(bars) >= days and float(bars.close[-1]) < float(bars.close[-days:].mean())


@dataclass
class Order:
    kind: str  # open, close, roll, settle
    position: Position
    contracts: int
    net: float
    commission: float
    status: str
    legs: list[dict[str, Any]]
    note: str = ""


@dataclass
class CycleResult:
    day: date
    reports: list[Report] = field(default_factory=list)
    orders: list[Order] = field(default_factory=list)
    fund_trades: list[FundTrade] = field(default_factory=list)


def describe(quotes: list[Quote], quantities: list[int]) -> list[dict[str, Any]]:
    return [{"right": q.right, "strike": q.strike, "expiration": q.expiration.isoformat(), "quantity": n,
             "bid": round(q.bid, 4), "ask": round(q.ask, 4)} for q, n in zip(quotes, quantities, strict=True)]


class PortfolioManager:
    name = "portfolio_manager"

    def __init__(self, config: dict[str, Any], broker: Broker) -> None:
        self.config, self.broker = config, broker
        self.screener, self.technical = Screener(config), TechnicalAnalyst(config)
        self.analyst, self.strategist = Analyst(config), Strategist(config)
        self.regime, self.allocator = MarketRegime(), Allocator(config)
        self.risk, self.positions = RiskManager(config), PositionManager(config)

    def run(self, market: Market, portfolio: Portfolio, opened_today: int = 0,
            closed_today: frozenset[str] = frozenset()) -> CycleResult:
        result = CycleResult(market.today)
        benchmark = self.config["benchmark"]
        result.reports.append(self.regime.review(market.bars(benchmark), market.iv(benchmark),
                                                 market.iv_history(benchmark)))
        self.allocator.update(market, portfolio)
        self._manage(market, portfolio, result)
        # The base exists only in the simulator. No share order is ever sent to a broker.
        if market.is_open and self.broker.name == "simulator" and self.allocator.due(market, portfolio):
            halted = self.risk.breaker.problem(portfolio) is not None
            reports, result.fund_trades = self.allocator.rebalance(market, portfolio, halted)
            result.reports += reports
        portfolio.peak_equity = max(portfolio.peak_equity, portfolio.equity)
        if market.is_open:
            # A symbol closed today waits until tomorrow, or a stop could be followed by the same trade.
            closed = closed_today | {o.position.symbol for o in result.orders if o.position.status == "closed"}
            self._enter(market, portfolio, result, opened_today, closed)
        else:
            result.reports.append(Report(self.name, "no_entries", None, None, ["The market is closed"]))
        return result

    # Exits

    def _manage(self, market: Market, portfolio: Portfolio, result: CycleResult) -> None:
        for position in list(portfolio.positions):
            view = self._view(market, position.symbol) if position.direction != "neutral" else None
            action = self.positions.review(market, position, view[1].verdict if view else None)
            if action.kind != "hold" and not market.is_open and action.kind != "settle":
                action = Action("hold", f"Waiting for the market to open. {action.reason}", [], [])
            result.reports.append(Report(self.positions.name, action.kind, position.symbol,
                                         round(position.unrealized_pnl, 2), [action.reason]))
            if action.kind == "settle":
                value = payoff.value_at(position.legs, position.spot, market.today, market.rate)
                self._close(market, portfolio, position, Fill(position.contracts, value, 0.0), action, result)
            elif action.kind in ("close", "roll"):
                fill = self.broker.execute(position.symbol, action.quotes, action.quantities, position.contracts)
                if fill.contracts != position.contracts:
                    # The broker works all-or-none, so nothing changed. Try again tomorrow.
                    self._record(result, action.kind, position, 0, fill, "not_filled", action.quotes,
                                 action.quantities)
                elif action.kind == "close":
                    self._close(market, portfolio, position, fill, action, result)
                else:
                    self._roll(market, portfolio, position, fill, action, result)

    def _record(self, result: CycleResult, kind: str, position: Position, contracts: int, fill: Fill,
                status: str, quotes: list[Quote], quantities: list[int]) -> None:
        result.orders.append(Order(kind, position, contracts, fill.net, fill.commission, status,
                                   describe(quotes, quantities) if quotes else [], fill.note))

    def _close(self, market: Market, portfolio: Portfolio, position: Position, fill: Fill, action: Action,
               result: CycleResult) -> None:
        portfolio.cash += fill.net * MULTIPLIER * position.contracts - fill.commission
        position.commissions += fill.commission
        position.realized_pnl = ((position.open_cash + fill.net) * MULTIPLIER * position.contracts
                                 - position.commissions)
        position.status, position.closed_on, position.exit_reason = "closed", market.today, action.reason
        position.mark = -fill.net
        portfolio.positions.remove(position)
        self._record(result, action.kind, position, position.contracts, fill, "filled", action.quotes,
                     action.quantities)

    def _roll(self, market: Market, portfolio: Portfolio, position: Position, fill: Fill, action: Action,
              result: CycleResult) -> None:
        portfolio.cash += fill.net * MULTIPLIER * position.contracts - fill.commission
        position.commissions += fill.commission
        position.open_cash += fill.net
        position.legs, position.rolls = action.new_legs or position.legs, position.rolls + 1
        position.max_profit, position.max_loss = payoff.extremes(position.legs, position.open_cash,
                                                                 position.spot, market.rate)
        self.positions.mark(market, position)
        self._record(result, "roll", position, position.contracts, fill, "filled", action.quotes,
                     action.quantities)

    # Entries

    def _view(self, market: Market, symbol: str) -> tuple[Report, Report] | None:
        bars, benchmark = market.bars(symbol), market.bars(self.config["benchmark"])
        if bars is None or benchmark is None or len(bars) < 252:
            return None
        technical, signals = self.technical.review(symbol, bars)
        beta = volatility.beta(bars.close, benchmark.close)
        rules = self.technical.charts.rules(symbol, bars) if self.config["analyst"].get("chart_timing") else None
        return technical, self.analyst.review(symbol, technical.details, signals, beta, rules)

    def _bear_blocked(self, market: Market, symbol: str) -> str | None:
        """Bear calls lose in a rising market, so they wait for one that falls."""
        needs = self.config["strategist"].get("bear_call_needs")
        if needs in ("market", "both") and not below_average(market.bars(self.config["benchmark"])):
            return "Bearish, but the market is above its 200-day average, so no bear call"
        if needs in ("symbol", "both") and not below_average(market.bars(symbol)):
            return "Bearish, but the symbol is above its 200-day average, so no bear call"
        return None

    def _enter(self, market: Market, portfolio: Portfolio, result: CycleResult, opened: int,
               closed: frozenset[str]) -> None:
        if blocked := self.risk.entries_blocked(portfolio, opened):
            result.reports.append(Report(self.risk.name, "entries_blocked", None, None, [blocked]))
            return
        universe, held = self.config["universe"], {p.symbol for p in portfolio.positions}
        candidates = []
        for symbol, info in universe.items():
            if symbol in held or symbol in closed:
                continue
            report = self.screener.review(market, symbol, info["kind"])
            result.reports.append(report)
            if report.verdict == "candidate":
                candidates.append(report)
        candidates.sort(key=lambda r: r.score or 0, reverse=True)

        proposals: list[Proposal] = []
        for screen in candidates[: self.config["screener"]["max_candidates"]]:
            symbol = screen.subject or ""
            view = self._view(market, symbol)
            if view is None:
                continue
            if view[1].verdict == "bearish" and (blocked := self._bear_blocked(market, symbol)):
                result.reports += [*view, Report(self.strategist.name, "no_trade", symbol, None, [blocked])]
                continue
            closes = market.bars(symbol).close  # type: ignore[union-attr]
            forecast = volatility.forecast_vol(closes, screen.details["iv"])
            report, proposal = self.strategist.review(market, symbol, universe[symbol]["group"], screen, view[1],
                                                      forecast)
            result.reports += [*view, report]
            if proposal:
                proposals.append(proposal)

        # Selling premium is the method, so it always goes first.
        proposals.sort(key=lambda p: (p.strategy in CREDIT, p.expected_value / p.max_loss), reverse=True)
        for proposal in proposals:
            if blocked := self.risk.entries_blocked(portfolio, opened):
                result.reports.append(Report(self.risk.name, "not_reviewed", proposal.symbol, None, [blocked]))
                continue
            report = self.risk.review(proposal, portfolio, market.today, market.rate)
            result.reports.append(report)
            if proposal.contracts and self._open(market, portfolio, proposal, result):
                opened += 1
        if not proposals:
            result.reports.append(Report(self.name, "hold_cash", None, None, ["No trade met every rule today"]))

    def _open(self, market: Market, portfolio: Portfolio, proposal: Proposal, result: CycleResult) -> bool:
        quantities = [leg.quantity for leg in proposal.legs]
        fill = self.broker.execute(proposal.symbol, proposal.quotes, quantities, proposal.contracts)
        max_profit, max_loss = payoff.extremes(proposal.legs, fill.net, proposal.spot, market.rate) \
            if fill.contracts else (proposal.max_profit, proposal.max_loss)
        position = Position(
            proposal.symbol, proposal.group, proposal.strategy, proposal.direction, proposal.legs,
            fill.contracts, market.today, fill.net, max_profit, max_loss, proposal.pop, proposal.spot,
            proposal.iv, proposal.iv_rank, proposal.beta, proposal.score, fill.commission, spot=proposal.spot,
            mark=sum(leg.quantity * q.mid for leg, q in zip(proposal.legs, proposal.quotes, strict=True)))
        if not fill.contracts:
            position.status = "cancelled"
            self._record(result, "open", position, 0, fill, "not_filled", proposal.quotes, quantities)
            return False
        portfolio.cash += fill.net * MULTIPLIER * fill.contracts - fill.commission
        portfolio.positions.append(position)
        self._record(result, "open", position, fill.contracts, fill, "filled", proposal.quotes, quantities)
        return True
