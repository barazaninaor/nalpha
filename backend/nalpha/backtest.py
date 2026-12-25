"""Backtest: replays history through the same Portfolio Manager that trades live."""
from __future__ import annotations

import copy
from datetime import date
from typing import Any

import numpy as np

from nalpha import risk_report
from nalpha.agents import performance, validator
from nalpha.agents.portfolio_manager import PortfolioManager
from nalpha.agents.technical import candles
from nalpha.broker.simulator import SimulatorBroker
from nalpha.data.market import Bars
from nalpha.data.synthetic import SyntheticMarket
from nalpha.domain import Portfolio, Position
from nalpha.quant import indicators

CAVEATS = [
    "Prices and implied volatility are real. Option quotes are modelled, with an assumed skew and spread.",
    "The symbols were chosen today, which flatters the past, above all for single stocks.",
    "After a 15% drawdown the system stops opening trades, and here nobody is present to resume it.",
    "Take profit and stop loss are checked once a day at the close. Live runs check about every 30 minutes.",
    "Cash earns no interest, and the S&P 500 comparison includes dividends.",
]


def curve_metrics(values: np.ndarray, days: list[date]) -> dict[str, float]:
    returns = np.diff(values) / values[:-1]
    years = max((days[-1] - days[0]).days / 365.25, 0.01)
    peak = np.maximum.accumulate(values)
    deviation = returns.std()
    return {
        "total_return_pct": round(float(values[-1] / values[0] - 1) * 100, 2),
        "cagr_pct": round(float((max(values[-1], 1) / values[0]) ** (1 / years) - 1) * 100, 2),
        "max_drawdown_pct": round(float((1 - values / peak).max()) * 100, 2),
        "volatility_pct": round(float(deviation * np.sqrt(252)) * 100, 2),
        "sharpe": round(float(returns.mean() / deviation * np.sqrt(252)), 2) if deviation > 0 else 0.0,
    }


def falling_months(values: np.ndarray, spy: np.ndarray, days: list[date]) -> dict[str, float]:
    """How the portfolio did in calendar months when the market fell. This is what steadiness means here."""
    ends = [i for i in range(len(days)) if i + 1 == len(days) or days[i + 1].month != days[i].month]
    own, market = (np.diff(x[[0, *ends]]) / x[[0, *ends[:-1]]] for x in (values, spy))
    down = market < 0
    if not down.any():
        return {"months": 0, "average_pct": 0.0, "market_pct": 0.0, "winning_pct": 0.0}
    return {"months": int(down.sum()), "average_pct": round(float(own[down].mean()) * 100, 2),
            "market_pct": round(float(market[down].mean()) * 100, 2),
            "winning_pct": round(float((own[down] > 0).mean()) * 100, 1)}


def run(config: dict[str, Any], bars: dict[str, Bars], ivs: dict[str, dict[date, float]],
        earnings: dict[str, list[date]], start: date, end: date) -> dict[str, Any]:
    config = copy.deepcopy(config)
    config["technical"]["chart_rules"] = False  # they explain, and do not trade. Skipping them saves time
    market = SyntheticMarket(bars, ivs, earnings, config["pricing"]["risk_free_rate"], config["backtest_model"])
    manager = PortfolioManager(config, SimulatorBroker(config))
    if config["analyst"].get("chart_timing"):  # every rule looks only backwards, so computing once is safe
        manager.technical.charts.history = {s: indicators.compute(candles(b)) for s, b in bars.items()}
    cash = float(config["execution"]["starting_cash"])
    portfolio = Portfolio(cash, cash)
    benchmark = bars[config["benchmark"]]
    days = [d for d in benchmark.days if start <= d <= end and d in ivs[config["benchmark"]]]
    trades: list[Position] = []
    regimes: dict[date, str] = {}
    equity, market_curve, risk_used, options = [], [], [], []
    for day in days:
        market.set_day(day)
        result = manager.run(market, portfolio)
        regimes[day] = next(r.verdict for r in result.reports if r.agent == "market_regime")
        trades += [o.position for o in result.orders if o.kind == "open" and o.status == "filled"]
        equity.append(portfolio.equity)
        options.append(sum(p.realized_pnl if p.realized_pnl is not None else p.unrealized_pnl for p in trades))
        risk_used.append(portfolio.risk / portfolio.equity * 100)
        market_curve.append(market.spot(config["benchmark"]))
    values = np.array(equity)
    halted = 1 - values / np.maximum.accumulate(values) >= config["risk"]["max_drawdown_pct"] / 100
    spy = np.array(market_curve, dtype=float)
    half = len(days) // 2
    metrics, holding = curve_metrics(values, days), curve_metrics(spy, days)
    step = max(1, len(days) // 400)
    keep = sorted({*range(0, len(days), step), len(days) - 1})
    return {
        "start": days[0].isoformat(), "end": days[-1].isoformat(),
        "metrics": metrics,
        "benchmark": holding,
        "falling_months": falling_months(values, spy, days),
        "first_half": curve_metrics(values[:half], days[:half]),
        "second_half": curve_metrics(values[half:], days[half:]),
        "halted_on": days[int(np.argmax(halted))].isoformat() if halted.any() else None,
        "average_risk_pct": round(float(np.mean(risk_used)), 1),
        "risk_report": risk_report.report(values, np.array(options), spy, days, [p.opened_on for p in trades]),
        "open_at_end": len(portfolio.positions),
        "performance": performance.review(trades) | {"by_regime": performance.by_regime(trades, regimes)},
        "validation": validator.review([(p.opened_on, p.realized_pnl) for p in trades
                                        if p.realized_pnl is not None], bool(halted.any()),
                                       (metrics["sharpe"], holding["sharpe"])),
        "curve": [{"day": days[i].isoformat(), "nalpha": round(float(values[i] / values[0] - 1) * 100, 2),
                   "spy": round(float(spy[i] / spy[0] - 1) * 100, 2)} for i in keep],
        "caveats": CAVEATS,
    }


SINGLES = ("short_put_spread", "short_call_spread", "iron_condor", "iron_butterfly", "call_debit_spread",
           "put_debit_spread", "calendar")


def without_base(config: dict[str, Any]) -> dict[str, Any]:
    changed = copy.deepcopy(config)
    changed["base"] = None
    changed["risk"]["max_total_risk_pct"] = 50
    return changed


def longer_trades(config: dict[str, Any]) -> dict[str, Any]:
    """The timing before 25 December 2026: enter near 45 days, leave near 15, take half of the profit."""
    changed = copy.deepcopy(config)
    changed["strategist"]["dte"]["credit"] = {"min": 30, "target": 45, "max": 60}
    changed["management"].update(exit_dte=15, stop_loss=0.5, exit_short_delta=None)
    changed["management"]["take_profit"].update(short_put_spread=0.5, short_call_spread=0.5)
    return changed


def first_method(config: dict[str, Any]) -> dict[str, Any]:
    """The method before December 2026: every structure, closer strikes, narrow wings, 37 symbols."""
    changed = longer_trades(without_base(config))
    changed["strategist"].update(only_strategies=None, bear_call_needs=None, buy_premium=True,
                                 wing_expected_move=0.35,
                                 iv_rank_aggressive=70,
                                 min_credit_to_width=0.20)
    changed["strategist"]["delta"]["spread_short"] = 0.30
    changed["screener"]["max_candidates"] = 15
    changed["universe"] = dict(list(config["universe"].items())[:37])
    return changed


def experiments(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Named variants, one question each. All but the current and wide ones start from the first method."""
    current, longer, config = config, longer_trades(config), first_method(config)
    premium = without_base(longer)

    def variant(**strategist: Any) -> dict[str, Any]:
        changed = copy.deepcopy(config)
        changed["strategist"].update(strategist)
        return changed

    etfs = copy.deepcopy(config)
    etfs["universe"] = {s: i for s, i in config["universe"].items() if i["kind"] == "etf"}
    neutral = copy.deepcopy(config)
    neutral["analyst"].update(bullish_at=1000, bearish_at=-1000)
    unlimited = copy.deepcopy(config)
    unlimited["risk"]["max_bought_risk_pct"] = None
    no_stops = copy.deepcopy(config)
    no_stops["management"]["stop_loss"] = None
    original = copy.deepcopy(current)
    original["universe"] = dict(list(current["universe"].items())[:37])
    no_stop = copy.deepcopy(current)
    no_stop["management"]["stop_loss"] = None
    base_only = copy.deepcopy(current)
    base_only["risk"]["max_new_positions_per_day"] = 0
    no_trend = copy.deepcopy(base_only)
    no_trend["base"]["trend_rule"] = False
    result = {
        "Current method": current,
        "Current method, original 37 symbols": original,
        "Current method, no base": without_base(current),
        "Current method, no stop loss": no_stop,
        "45 days, half profit": longer,
        "45 days, half profit, no base": premium,
        "Base only": base_only,
        "Base only, no trend rule": no_trend,
        "First method": config,
        "First method, no stop loss": no_stops,
        "First method, no limit on buying": unlimited,
        "Sell premium only": variant(buy_premium=False),
        "Sell premium only, from IV Rank 30": variant(buy_premium=False, iv_rank_sell=30),
        "First method, ETFs only": etfs,
        "No direction forecast": neutral,
        "Iron condor, any IV Rank": variant(force_strategy="iron_condor"),
    }
    # One change each to the current method, chosen before looking at any result.
    for name, part, change in (
            ("one new trade a day", "risk", {"max_new_positions_per_day": 1}),
            ("half size", "risk", {"credit_risk_min_pct": 0.75, "credit_risk_max_pct": 1.5}),
            ("tighter group limit", "risk", {"max_group_risk_pct": 7.5}),
            ("held until 1 day left", "management", {"exit_dte": 1}),
            ("paying the full spread", "execution", {"slippage": 1.0})):
        result[f"Current method, {name}"] = copy.deepcopy(current)
        result[f"Current method, {name}"][part].update(change)
    for name in SINGLES:
        result[f"Only {name.replace('_', ' ')}"] = variant(only_strategies=[name])
        result[f"Only {name.replace('_', ' ')}"]["risk"]["max_bought_risk_pct"] = None
    bull = ["short_put_spread", "call_debit_spread"]
    for name, strategies, timing in (
            ("Bull put and bull call", bull, None),
            ("Bull put and bull call, charts agree", bull, "agree"),
            ("Bull put and bull call, on dips", bull, "dip"),
            ("Bull put, bull call and bear call", [*bull, "short_call_spread"], None),
            ("Bull put, bull call and bear call, charts agree", [*bull, "short_call_spread"], "agree")):
        result[name] = variant(only_strategies=strategies)
        result[name]["analyst"]["chart_timing"] = timing
        result[name]["risk"]["max_bought_risk_pct"] = None
    for name, strategies in (("Bull put only", ["short_put_spread"]), ("Bear call only", ["short_call_spread"]),
                             ("Bull put and bear call", ["short_put_spread", "short_call_spread"]),
                             ("Bull put and iron condor", ["short_put_spread", "iron_condor"]),
                             ("Bull put, bear call and condor",
                              ["short_put_spread", "short_call_spread", "iron_condor"])):
        result[f"{name}, wide"] = copy.deepcopy(premium)
        result[f"{name}, wide"]["strategist"]["only_strategies"] = strategies
        result[f"{name}, wide"]["strategist"]["bear_call_needs"] = None
    # When is a bear call right? Three definitions of "falling", fixed before looking at any result.
    for name, needs in (("market falling", "market"), ("symbol falling", "symbol"), ("both falling", "both")):
        for title, strategies in (("Bull put, bear call when", ["short_put_spread", "short_call_spread"]),
                                  ("Bear call only when", ["short_call_spread"])):
            if needs == "both" and len(strategies) == 2:
                continue  # that is the current method without its base
            result[f"{title} {name}"] = copy.deepcopy(premium)
            result[f"{title} {name}"]["strategist"].update(only_strategies=strategies, bear_call_needs=needs)
    # Suggested by 30 years of S&P 500: shorter trades, and leaving when the sold option comes under pressure.
    for name, start, short, by_delta, target in (
            ("No base, 25 days", premium, True, False, 0.5), ("No base, 30 delta exit", premium, False, True, 0.5),
            ("No base, 25 days and 30 delta exit", premium, True, True, 0.5),
            ("No base, 25 days, 30 delta exit, no profit target", premium, True, True, None),
            ("With base, 25 days and 30 delta exit", longer, True, True, 0.5),
            ("With base, 25 days, 30 delta exit, no profit target", longer, True, True, None)):
        result[name] = copy.deepcopy(start)
        rules = result[name]["management"]
        if short:
            result[name]["strategist"]["dte"]["credit"] = {"min": 18, "target": 25, "max": 38}
            rules["exit_dte"] = 5
        if by_delta:
            rules.update(exit_short_delta=0.30, stop_loss=None)
        rules["take_profit"].update(short_put_spread=target, short_call_spread=target)
    return result
