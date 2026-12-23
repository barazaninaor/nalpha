"""Virtual execution with slippage and commissions."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from nalpha.broker.fills import net_cash
from nalpha.domain import Quote


@dataclass(frozen=True)
class Fill:
    contracts: int      # 0 when the order was not filled
    net: float          # cash per share, + received
    commission: float   # dollars
    note: str = ""


class Broker(Protocol):
    name: str

    def execute(self, symbol: str, quotes: Sequence[Quote], quantities: Sequence[int], contracts: int) -> Fill: ...


class SimulatorBroker:
    name = "simulator"

    def __init__(self, config: dict[str, Any]) -> None:
        self.slippage = config["execution"]["slippage"]
        self.commission = config["execution"]["commission_per_contract"]

    def execute(self, symbol: str, quotes: Sequence[Quote], quantities: Sequence[int], contracts: int) -> Fill:
        traded = sum(abs(q) for q in quantities) * contracts
        return Fill(contracts, net_cash(quotes, quantities, self.slippage), traded * self.commission)
