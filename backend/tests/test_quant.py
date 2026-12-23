from datetime import date

import numpy as np
import pytest

from nalpha.domain import Leg
from nalpha.quant import black_scholes as bs
from nalpha.quant import payoff, volatility

EXP, TODAY = date(2026, 7, 17), date(2026, 6, 2)


def test_price_matches_textbook_value():
    # Hull: S=42, K=40, r=10%, sigma=20%, T=0.5
    assert bs.price("C", 42, 40, 0.5, 0.2, 0.1) == pytest.approx(4.76, abs=0.005)
    assert bs.price("P", 42, 40, 0.5, 0.2, 0.1) == pytest.approx(0.81, abs=0.005)


def test_put_call_parity():
    call, put = (bs.price(r, 100, 95, 0.3, 0.25, 0.04) for r in "CP")
    assert call - put == pytest.approx(100 - 95 * np.exp(-0.04 * 0.3))


@pytest.mark.parametrize("right,strike,iv", [("C", 110, 0.18), ("P", 85, 0.45), ("C", 100, 1.2)])
def test_implied_vol_recovers_input(right, strike, iv):
    value = bs.price(right, 100, strike, 0.12, iv, 0.04)
    assert bs.implied_vol(right, value, 100, strike, 0.12, 0.04) == pytest.approx(iv, abs=1e-3)


def test_implied_vol_rejects_impossible_price():
    assert bs.implied_vol("C", 5, 120, 100, 0.1, 0.04) is None


def test_greeks_match_finite_differences():
    g = bs.greeks("P", 100, 95, 0.2, 0.3, 0.04)

    def p(s=100, t=0.2, v=0.3):
        return bs.price("P", s, 95, t, v, 0.04)
    assert g["delta"] == pytest.approx((p(100.01) - p(99.99)) / 0.02, abs=1e-4)
    assert g["vega"] == pytest.approx((p(v=0.305) - p(v=0.295)), abs=1e-4)
    assert g["theta"] == pytest.approx(p(t=0.2 - 1 / 365) - p(), abs=1e-3)


def test_iv_rank_uses_range_not_level():
    history = np.array([0.2, 0.4])
    assert volatility.iv_rank(history, 0.3) == pytest.approx(50)
    assert volatility.iv_rank(history, 0.5) == 100
    assert volatility.iv_rank(np.array([0.2, 0.2]), 0.2) == 50


def test_beta_of_leveraged_copy():
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 300)
    assert volatility.beta(np.exp(np.cumsum(2 * r)), np.exp(np.cumsum(r))) == pytest.approx(2)


def condor():
    return [Leg("P", 90, EXP, -1, 0.2), Leg("P", 85, EXP, 1, 0.2), Leg("C", 110, EXP, -1, 0.2),
            Leg("C", 115, EXP, 1, 0.2)]


def test_condor_extremes():
    profit, loss = payoff.extremes(condor(), 1.5, 100, 0.04)
    assert (profit, loss) == pytest.approx((1.5, 3.5))


def test_debit_spread_extremes():
    legs = [Leg("C", 100, EXP, 1, 0.2), Leg("C", 110, EXP, -1, 0.2)]
    assert payoff.extremes(legs, -4, 100, 0.04) == pytest.approx((6, 4))


def test_naked_call_is_refused():
    with pytest.raises(ValueError, match="Undefined risk"):
        payoff.extremes([Leg("C", 110, EXP, -1, 0.2)], 1, 100, 0.04)


def test_fair_trade_has_no_expected_value():
    legs = condor()
    t = (EXP - TODAY).days / 365
    net = -sum(leg.quantity * bs.price(leg.right, 100, leg.strike, t, 0.2, 0.0) for leg in legs)
    pop, value = payoff.outcome(legs, net, 100, 0.2, TODAY, 0.0)
    assert value == pytest.approx(0, abs=0.01)
    assert payoff.outcome(legs, net, 100, 0.14, TODAY, 0.0)[0] > pop  # calmer market, more often a win


@pytest.mark.parametrize("right,long,short", [("C", 100, 108), ("P", 100, 92), ("C", 108, 100), ("P", 92, 100)])
def test_fairly_priced_trades_have_no_edge_in_either_direction(right, long, short):
    today, expiration, vol, rate = date(2026, 1, 2), date(2026, 3, 13), 0.3, 0.04
    legs = [Leg(right, long, expiration, 1, vol), Leg(right, short, expiration, -1, vol)]
    net = -payoff.value_at(legs, 100, today, rate)
    _, value = payoff.outcome(legs, net, 100, vol, today, rate)
    assert value == pytest.approx(0, abs=0.01)


def test_skew_alone_is_not_an_edge():
    # Real SPY quotes, 23 December 2026: the lower strike carries the higher volatility.
    today, expiration, rate, atm = date(2026, 12, 23), date(2027, 3, 19), 0.04, 0.15
    legs = [Leg("P", 750, expiration, 1, 0.140), Leg("P", 710, expiration, -1, 0.174)]
    net = -payoff.value_at(legs, 733, today, rate)
    assert payoff.outcome(legs, net, 733, atm, today, rate)[1] / -net > 0.1  # what flat volatility claims
    assert payoff.outcome(legs, net, 733, atm, today, rate, atm_iv=atm)[1] == pytest.approx(0, abs=0.01)
