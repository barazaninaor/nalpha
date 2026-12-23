from __future__ import annotations

import numpy as np


def iv_rank(history: np.ndarray, current: float) -> float:
    """Option Alpha IV rank: where today sits between the year's low and high, 0 to 100."""
    low, high = min(float(history.min()), current), max(float(history.max()), current)
    return 50.0 if high <= low else (current - low) / (high - low) * 100


def realized_vol(closes: np.ndarray, days: int = 20) -> float | None:
    if len(closes) < days + 1:
        return None
    returns = np.diff(np.log(closes[-days - 1:]))
    return float(returns.std(ddof=1) * np.sqrt(252))


def forecast_vol(closes: np.ndarray, iv: float) -> float:
    """What volatility will probably be: half recent and longer realised volatility, half implied."""
    recent, longer = realized_vol(closes, 20), realized_vol(closes, 60)
    if recent is None or longer is None:
        return iv
    return 0.25 * recent + 0.25 * longer + 0.5 * iv


def beta(closes: np.ndarray, benchmark: np.ndarray, days: int = 252) -> float:
    n = min(len(closes), len(benchmark), days + 1)
    if n < 61:
        return 1.0
    own, market = np.diff(np.log(closes[-n:])), np.diff(np.log(benchmark[-n:]))
    variance = market.var()
    return float(np.cov(own, market, bias=True)[0, 1] / variance) if variance > 0 else 1.0
