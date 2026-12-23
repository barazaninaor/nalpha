from __future__ import annotations

from collections.abc import Sequence

from nalpha.domain import Quote


def net_cash(quotes: Sequence[Quote], quantities: Sequence[int], slippage: float) -> float:
    """Cash per share from trading the legs. Buys pay above mid and sells receive below it."""
    total = 0.0
    for quote, quantity in zip(quotes, quantities, strict=True):
        half = (quote.ask - quote.bid) / 2 * slippage
        total -= quantity * (quote.mid + (half if quantity > 0 else -half))
    return total
