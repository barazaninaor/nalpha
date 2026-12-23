"""Payoff, probability of profit and expected value of a multi-leg trade."""
from __future__ import annotations

from datetime import date
from math import exp, sqrt

import numpy as np

from nalpha.domain import Leg
from nalpha.quant import black_scholes as bs


def value_at(legs: list[Leg], spot: float, on: date, rate: float, iv_shift: float = 0.0) -> float:
    """Model value per share of the legs. `iv_shift` is relative: 0.5 means IV up by half."""
    total = 0.0
    for leg in legs:
        t = max((leg.expiration - on).days, 0) / 365
        total += leg.quantity * bs.price(leg.right, spot, leg.strike, t, leg.iv * (1 + iv_shift), rate)
    return total


def expiry_grid(spot: float, vol: float, t: float, rate: float, drift_sd: float = 0.0, points: int = 161):
    """Prices at expiration and their lognormal probabilities.

    Centred on the forward, like the option prices themselves. Centring on spot would make every
    bullish trade look worse, and every bearish trade better, than it is.
    """
    z = np.linspace(-4, 4, points)
    weights = np.exp(-z * z / 2)
    weights /= weights.sum()
    sd = vol * sqrt(t)
    prices = spot * np.exp(rate * t + (z + drift_sd) * sd - sd * sd / 2)
    return prices, weights


def outcome(legs: list[Leg], net: float, spot: float, vol: float, on: date, rate: float,
            drift_sd: float = 0.0, atm_iv: float | None = None) -> tuple[float, float]:
    """(probability of profit, expected profit per share) at the first expiration.

    With `atm_iv`, each leg keeps its own skew, scaled to the volatility forecast. A flat volatility
    would mistake ordinary skew for free profit, nearly always in bearish spreads.
    """
    first = min(leg.expiration for leg in legs)
    t = max((first - on).days, 1) / 365
    prices, weights = expiry_grid(spot, vol, t, rate, drift_sd)
    values = np.zeros_like(prices)
    for leg in legs:
        if leg.expiration == first:
            sign = 1 if leg.right == "C" else -1
            values += leg.quantity * np.maximum(sign * (prices - leg.strike), 0)
        else:
            left = (leg.expiration - first).days / 365
            values += leg.quantity * np.array(
                [bs.price(leg.right, float(p), leg.strike, left, leg.iv, rate) for p in prices])
    pop = float(weights[values + net > 0].sum())
    if atm_iv and all(leg.expiration == first for leg in legs):
        tilted = spot * exp(drift_sd * vol * sqrt(t))
        return pop, net + sum(leg.quantity * bs.price(leg.right, tilted, leg.strike, t, leg.iv * vol / atm_iv,
                                                      rate) for leg in legs)
    return pop, float(net + (weights * values).sum() * exp(-rate * t))


def extremes(legs: list[Leg], net: float, spot: float, rate: float) -> tuple[float, float]:
    """(max profit, max loss) per share, both positive. Exact for single-expiration trades."""
    first = min(leg.expiration for leg in legs)
    if any(leg.expiration != first for leg in legs):
        # Calendar: the most that can be lost is the debit. The best case is a pin at the strike.
        best = max(net + value_at(legs, p, first, rate) for p in np.linspace(spot * 0.8, spot * 1.2, 81))
        return best, -net
    if sum(leg.quantity for leg in legs if leg.right == "C") < 0:
        raise ValueError("Undefined risk: net short calls")
    profits = [net + value_at(legs, p, first, rate) for p in (1e-9, *(leg.strike for leg in legs), spot * 10)]
    return max(profits), -min(profits)
