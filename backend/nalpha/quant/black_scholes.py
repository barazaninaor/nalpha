"""European option pricing. American early-exercise value is ignored, which is small
for the out-of-the-money, short-dated options traded here."""
from __future__ import annotations

from math import erf, exp, log, pi, sqrt

_SQRT2 = sqrt(2.0)


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + erf(x / _SQRT2))


def _d1(spot: float, strike: float, t: float, iv: float, rate: float) -> float:
    return (log(spot / strike) + (rate + iv * iv / 2) * t) / (iv * sqrt(t))


def price(right: str, spot: float, strike: float, t: float, iv: float, rate: float) -> float:
    if t <= 0 or iv <= 0:
        return max(0.0, spot - strike) if right == "C" else max(0.0, strike - spot)
    d1 = _d1(spot, strike, t, iv, rate)
    d2 = d1 - iv * sqrt(t)
    discounted = strike * exp(-rate * t)
    if right == "C":
        return spot * norm_cdf(d1) - discounted * norm_cdf(d2)
    return discounted * norm_cdf(-d2) - spot * norm_cdf(-d1)


def delta(right: str, spot: float, strike: float, t: float, iv: float, rate: float) -> float:
    if t <= 0 or iv <= 0:
        in_money = spot > strike if right == "C" else spot < strike
        return (1.0 if right == "C" else -1.0) if in_money else 0.0
    call = norm_cdf(_d1(spot, strike, t, iv, rate))
    return call if right == "C" else call - 1.0


def greeks(right: str, spot: float, strike: float, t: float, iv: float, rate: float) -> dict[str, float]:
    """Per share. Theta is per calendar day and vega per volatility point."""
    result = {"delta": delta(right, spot, strike, t, iv, rate), "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    if t <= 0 or iv <= 0:
        return result
    d1 = _d1(spot, strike, t, iv, rate)
    d2 = d1 - iv * sqrt(t)
    density = exp(-d1 * d1 / 2) / sqrt(2 * pi)
    result["gamma"] = density / (spot * iv * sqrt(t))
    result["vega"] = spot * density * sqrt(t) / 100
    carry = rate * strike * exp(-rate * t) * (norm_cdf(d2) if right == "C" else -norm_cdf(-d2))
    result["theta"] = (-spot * density * iv / (2 * sqrt(t)) - carry) / 365
    return result


def implied_vol(right: str, value: float, spot: float, strike: float, t: float, rate: float) -> float | None:
    """Volatility that reproduces `value`, or None when no volatility between 1% and 500% does."""
    if t <= 0 or value <= 0:
        return None
    low, high = 0.01, 5.0
    if not price(right, spot, strike, t, low, rate) < value < price(right, spot, strike, t, high, rate):
        return None
    for _ in range(50):
        middle = (low + high) / 2
        if price(right, spot, strike, t, middle, rate) < value:
            low = middle
        else:
            high = middle
        if high - low < 1e-5:
            break
    return (low + high) / 2
