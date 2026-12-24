from datetime import date, timedelta

import numpy as np
import pytest

from nalpha.agents.portfolio_manager import PortfolioManager
from nalpha.agents.position_manager import PositionManager
from nalpha.agents.risk import RiskManager
from nalpha.agents.strategist import ContractBuilder, NoTrade, StrategySelector
from nalpha.broker.fills import net_cash
from nalpha.broker.simulator import Fill, SimulatorBroker
from nalpha.config import strategy
from nalpha.domain import CREDIT, Portfolio, Position, Quote
from tests.conftest import wave

TODAY = date(2026, 6, 12)


def build(config, market, strategy, symbol="SPY", direction="neutral", score=0, vol=0.2, rank=80):
    return ContractBuilder(config).build(market, symbol, "us_index", strategy, direction, score, rank, 1.0, vol)


def opened(config, market, strategy, contracts=2, **kwargs):
    config["strategist"]["min_expected_value"] = -9
    proposal = build(config, market, strategy, **kwargs)
    proposal.contracts = contracts
    portfolio = Portfolio(100_000, 100_000)
    manager = PortfolioManager(config, SimulatorBroker(config))
    from nalpha.agents.portfolio_manager import CycleResult
    assert manager._open(market, portfolio, proposal, CycleResult(TODAY))
    return portfolio, portfolio.positions[0], manager


@pytest.mark.parametrize("rank,direction,expected", [
    (85, "neutral", "iron_butterfly"), (60, "neutral", "iron_condor"), (60, "bullish", "short_put_spread"),
    (90, "bearish", "short_call_spread"), (30, "bullish", "call_debit_spread"),
    (10, "bearish", "put_debit_spread"),
    (20, "neutral", "calendar")])
def test_strategy_matrix(config, rank, direction, expected):
    assert StrategySelector(config["strategist"]).select(rank, direction, 1.2, "normal") == expected


@pytest.mark.parametrize("args", [(80, "neutral", 0.8, "normal"), (60, "neutral", 1.2, "speculative"),
                                  (40, "neutral", 1.2, "normal")])
def test_no_trade_cases(config, args):
    with pytest.raises(NoTrade):
        StrategySelector(config["strategist"]).select(*args)


@pytest.mark.parametrize("strategy", ["short_put_spread", "short_call_spread", "iron_condor", "iron_butterfly",
                                      "call_debit_spread", "put_debit_spread", "calendar"])
def test_every_structure_is_defined_risk_and_balanced(config, make_market, strategy):
    config["strategist"]["min_expected_value"] = -9
    config["strategist"]["min_credit_to_width"] = 0
    p = build(config, make_market({"SPY": wave()}), strategy)
    assert (p.net > 0) == (strategy in CREDIT)
    assert p.max_loss > 0 and p.max_profit > 0
    assert sum(leg.quantity for leg in p.legs) == 0
    if strategy != "calendar":
        for spot in np.linspace(1, 400, 200):
            pnl = p.net + sum(leg.quantity * max((spot - leg.strike) * (1 if leg.right == "C" else -1), 0)
                              for leg in p.legs)
            assert -p.max_loss - 1e-9 <= pnl <= p.max_profit + 1e-9


def test_condor_short_legs_are_near_15_delta(config, make_market):
    config["strategist"]["min_expected_value"] = -9
    config["strategist"]["min_credit_to_width"] = 0
    p = build(config, make_market({"SPY": wave()}), "iron_condor")
    shorts = [abs(q.delta) for leg, q in zip(p.legs, p.quotes, strict=True) if leg.quantity < 0]
    assert all(0.08 < d < 0.22 for d in shorts)


def test_illiquid_quotes_are_refused(config, make_market):
    config["backtest_model"]["half_spread_pct"] = 0.3
    with pytest.raises(NoTrade, match="liquid"):
        build(config, make_market({"SPY": wave()}), "iron_condor")


def test_slippage_always_costs():
    quotes = [Quote(100, "C", TODAY, 1.0, 1.2, 0.2, 0.5), Quote(105, "C", TODAY, 0.4, 0.5, 0.2, 0.3)]
    there, back = net_cash(quotes, [1, -1], 0.5), net_cash(quotes, [-1, 1], 0.5)
    assert there + back == pytest.approx(-0.15)
    assert net_cash(quotes, [1, -1], 0) + net_cash(quotes, [-1, 1], 0) == pytest.approx(0)


def test_open_then_close_cash_equals_realized_pnl(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, position, manager = opened(config, market, "short_put_spread")
    assert portfolio.equity < 100_000  # slippage and commission are felt immediately
    market.set_day(TODAY - timedelta(days=0))
    market.today = position.expiration - timedelta(days=10)
    market._index["SPY"][market.today] = len(market._bars["SPY"].close) - 1
    market._ivs["SPY"][market.today] = 0.3
    market._quotes = {}
    market.is_open = True
    result = manager.run(market, portfolio, opened_today=99)
    assert result.orders[0].kind == "close" and "Time exit" in position.exit_reason
    assert portfolio.cash - 100_000 == pytest.approx(position.realized_pnl)
    assert portfolio.positions == []


def test_profit_target_closes(config, make_market):
    market = make_market({"SPY": wave()})
    _, position, _ = opened(config, market, "iron_condor")
    market._ivs["SPY"][TODAY] = 0.08  # volatility collapses, so the options sold lose their value
    market._quotes = {}
    action = PositionManager(config).review(market, position, None)
    assert action.kind == "close" and "Profit target" in action.reason


def test_stop_loss_closes_and_the_symbol_waits_a_day(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, position, manager = opened(config, market, "short_put_spread")
    market._bars["SPY"].close[-1] *= 0.85
    market._quotes = {}
    result = manager.run(market, portfolio)
    assert "Stop loss" in position.exit_reason and position.realized_pnl < 0
    assert [o.kind for o in result.orders] == ["close"] and portfolio.positions == []
    assert not manager.run(market, portfolio, closed_today=frozenset({"SPY"})).orders


def test_small_loss_does_not_trigger_the_stop(config, make_market):
    market = make_market({"SPY": wave()})
    _, position, _ = opened(config, market, "short_put_spread")
    market._bars["SPY"].close[-1] *= 0.995
    market._quotes = {}
    assert PositionManager(config).review(market, position, None).kind == "hold"


def test_stop_loss_can_be_turned_off(config, make_market):
    config["management"]["stop_loss"] = None
    market = make_market({"SPY": wave()})
    _, position, _ = opened(config, market, "short_put_spread")
    market._bars["SPY"].close[-1] *= 0.85
    market._quotes = {}
    assert PositionManager(config).review(market, position, None).kind == "hold"


def test_condor_rolls_untested_side_for_credit(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, position, manager = opened(config, market, "iron_condor")
    calls = sorted(leg.strike for leg in position.legs if leg.right == "C")
    credit, contracts = position.open_cash, position.contracts
    market._bars["SPY"].close[-1] *= 0.94
    market._quotes = {}
    result = manager.run(market, portfolio, opened_today=99)
    assert result.orders[0].kind == "roll"
    after = sorted(leg.strike for leg in position.legs if leg.right == "C")
    assert after[0] < calls[0] and position.open_cash > credit and position.contracts == contracts
    assert after[1] - after[0] == pytest.approx(calls[1] - calls[0])


def test_failed_roll_or_close_changes_nothing(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, position, manager = opened(config, market, "iron_condor")

    class Dead:
        name = "dead"

        def execute(self, *_):
            return Fill(0, 0.0, 0.0, "no fill")
    manager.broker = Dead()
    market._ivs["SPY"][TODAY] = 0.08
    market._quotes = {}
    cash = portfolio.cash
    result = manager.run(market, portfolio, opened_today=99)
    assert result.orders[0].status == "not_filled"
    assert portfolio.cash == cash and position.status == "open" and portfolio.positions == [position]


def test_sizing_scale(config):
    sizer = RiskManager(config).sizer
    assert sizer.budget_pct("iron_condor", 50) == 1.5
    assert sizer.budget_pct("iron_condor", 100) == 3.0
    assert sizer.budget_pct("calendar", 10) == 1.0


def risk_case(config, make_market, **portfolio_args):
    config["strategist"]["min_expected_value"] = -9
    proposal = build(config, make_market({"SPY": wave()}), "iron_condor")
    portfolio = Portfolio(**({"cash": 100_000, "peak_equity": 100_000} | portfolio_args))
    return RiskManager(config), proposal, portfolio


def test_risk_never_exceeds_budget(config, make_market):
    risk, proposal, portfolio = risk_case(config, make_market)
    report = risk.review(proposal, portfolio, TODAY, 0.04)
    assert report.verdict == "approved"
    assert 0 < proposal.contracts * proposal.risk_per_contract <= 3_000


def test_risk_vetoes(config, make_market):
    risk, proposal, portfolio = risk_case(config, make_market, cash=5_000, peak_equity=5_000)
    assert risk.review(proposal, portfolio, TODAY, 0.04).verdict == "vetoed"
    config["risk"]["max_stress_loss_pct"] = 0.01
    risk, proposal, portfolio = risk_case(config, make_market)
    report = risk.review(proposal, portfolio, TODAY, 0.04)
    assert report.verdict == "vetoed" and proposal.contracts == 0 and "Stress" in report.reasons[0]


def test_group_and_symbol_limits(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, position, _ = opened(config, market, "iron_condor", contracts=64)
    risk = RiskManager(config)
    again = build(config, market, "iron_condor")
    assert "already" in risk.review(again, portfolio, TODAY, 0.04).reasons[0]
    again.symbol = "QQQ"
    assert "Group" in risk.review(again, portfolio, TODAY, 0.04).reasons[0]


def test_circuit_breakers(config):
    risk = RiskManager(config)
    assert "Drawdown" in risk.entries_blocked(Portfolio(80_000, 100_000), 0)
    assert "halted" in risk.entries_blocked(Portfolio(100_000, 100_000, halted=True), 0)
    assert "Daily" in risk.entries_blocked(Portfolio(100_000, 100_000), 3)
    assert risk.entries_blocked(Portfolio(100_000, 100_000), 0) is None


def test_full_cycle_respects_limits_and_explains(config, make_market):
    paths = {s: wave(size=0.02 + i / 5000) for i, s in enumerate(config["universe"])}
    market = make_market(paths, iv_now=0.31)
    portfolio = Portfolio(100_000, 100_000)
    result = PortfolioManager(config, SimulatorBroker(config)).run(market, portfolio)
    assert 1 <= len(portfolio.positions) <= 3
    assert all(r.reasons for r in result.reports)
    assert all(p.risk <= 3_050 for p in portfolio.positions)


def test_earnings_block_entry(config, make_market):
    from nalpha.agents.screener import Screener
    paths = {"SPY": wave(), "AAPL": wave()}
    screener = Screener(config)
    near = make_market(paths, earnings={"AAPL": [date(2026, 6, 25)]})
    far = make_market(paths, earnings={"AAPL": [date(2026, 8, 25)]})
    assert screener.review(near, "AAPL", "stock").verdict == "rejected"
    assert screener.review(far, "AAPL", "stock").verdict == "candidate"


def test_closed_market_opens_nothing(config, make_market):
    market = make_market({s: wave() for s in config["universe"]}, iv_now=0.31)
    market.is_open = False
    portfolio = Portfolio(100_000, 100_000)
    assert PortfolioManager(config, SimulatorBroker(config)).run(market, portfolio).orders == []


def test_backtest_analysis_cannot_see_today(make_market):
    market = make_market({"SPY": wave()})
    assert market.bars("SPY").days[-1] < TODAY
    assert len(market.iv_history("SPY")) == 252


def test_bought_premium_is_capped_but_selling_is_not(config, make_market):
    market = make_market({"SPY": wave()})
    portfolio, held, _ = opened(config, market, "put_debit_spread", contracts=1)
    held.symbol, held.group = "TLT", "bonds"
    held.contracts = int(2_000 // (held.max_loss * 100)) + 1  # the whole 2% is in use
    risk = RiskManager(config)
    buy, sell = build(config, market, "put_debit_spread"), build(config, market, "iron_condor")
    assert "bought premium" in risk.review(buy, portfolio, TODAY, 0.04).reasons[0]
    assert risk.review(sell, portfolio, TODAY, 0.04).verdict == "approved"


def test_premium_can_be_sell_only(config):
    config["strategist"]["buy_premium"] = False
    with pytest.raises(NoTrade, match="hold cash"):
        StrategySelector(config["strategist"]).select(20, "bearish", 1.2, "normal")


@pytest.mark.parametrize("direction,expected", [
    ("bullish", "short_put_spread"), ("bearish", "short_call_spread")])
def test_current_method_sells_on_both_sides(make_market, direction, expected):
    current = strategy()
    selector = StrategySelector(current["strategist"])
    assert selector.select(85, direction, 1.2, "normal") == expected
    for rank, view in ((20, direction), (85, "neutral")):
        with pytest.raises(NoTrade):
            selector.select(rank, view, 1.2, "normal")
    proposal = build(current, make_market({"SPY": wave()}), expected)
    assert proposal.net > 0 and proposal.pop > 0.7 and proposal.max_loss > 0


def test_universe_is_wide_and_every_symbol_has_a_group():
    universe = strategy()["universe"]
    assert len(universe) >= 100 and all(i["group"] and i["kind"] in ("etf", "stock") for i in universe.values())


def test_screener_skips_cheap_options_when_the_method_only_sells(config, make_market):
    from nalpha.agents.screener import Screener
    market = make_market({"SPY": wave()}, iv_now=0.01)
    assert Screener(config).review(market, "SPY", "etf").verdict == "candidate"
    config["strategist"]["buy_premium"] = False
    report = Screener(config).review(market, "SPY", "etf")
    assert report.verdict == "rejected" and "too low to sell" in report.reasons[0] and "iv_rank" in report.details


def test_bear_call_waits_for_a_falling_market_and_symbol(make_market):
    from nalpha.agents.portfolio_manager import PortfolioManager
    up, down = np.linspace(100, 200, 700), np.linspace(200, 100, 700)
    manager = PortfolioManager(strategy(), SimulatorBroker(strategy()))
    blocked = {(m, s): manager._bear_blocked(make_market({"SPY": spy, "AAPL": stock}), "AAPL") is not None
               for m, spy in (("up", up), ("down", down)) for s, stock in (("up", up), ("down", down))}
    assert blocked == {("up", "up"): True, ("up", "down"): True, ("down", "up"): True, ("down", "down"): False}


def test_short_delta_exit_is_optional_and_only_under_pressure(config, make_market):
    from nalpha.agents.position_manager import PositionManager
    config["management"].update(stop_loss=None, exit_dte=0)
    market = make_market({"SPY": wave()})
    proposal = build(config, market, "short_put_spread")
    position = Position("SPY", "us_index", "short_put_spread", "neutral", proposal.legs, 1, market.today,
                        proposal.net, proposal.max_profit, proposal.max_loss, proposal.pop, proposal.spot,
                        proposal.iv, 80, 1.0)
    held = abs(proposal.quotes[0].delta)
    for limit, expected in ((None, "hold"), (held + 0.05, "hold"), (held - 0.05, "close")):
        config["management"]["exit_short_delta"] = limit
        assert PositionManager(config).review(market, position, None).kind == expected
