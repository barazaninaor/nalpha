"""IBKR paper execution. Off by default, local machine only.

Three locks must all open before an order can leave: a paper port, an account number that starts
with D (IBKR's paper prefix), and an exact match with IB_ACCOUNT.
"""
from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any

from nalpha.broker.fills import net_cash
from nalpha.broker.simulator import Fill
from nalpha.domain import Quote

PAPER_PORTS = {7497, 4002}


class AccountRefused(RuntimeError):
    pass


def check_account(port: int, managed: Sequence[str], expected: str) -> str:
    if port not in PAPER_PORTS:
        raise AccountRefused(f"Port {port} is not a paper trading port")
    if not expected:
        raise AccountRefused("IB_ACCOUNT is not set")
    if not expected.upper().startswith("D"):
        raise AccountRefused("IB_ACCOUNT is not a paper account")
    if list(managed) != [expected]:
        raise AccountRefused("The account open in TWS is not the Nalpha account")
    return expected


class IbkrPaperBroker:
    name = "ibkr_paper"

    def __init__(self, config: dict[str, Any], ib: Any = None, wait_seconds: int = 60) -> None:
        self.slippage = config["execution"]["slippage"]
        self.wait_seconds = wait_seconds
        port = int(os.getenv("IB_PORT", "7497"))
        if ib is None:
            from ib_async import IB
            ib = IB()
            if port not in PAPER_PORTS:
                raise AccountRefused(f"Port {port} is not a paper trading port")
            ib.connect(os.getenv("IB_HOST", "127.0.0.1"), port, clientId=int(os.getenv("IB_CLIENT_ID", "917")),
                       timeout=15)
        self.ib, self.port = ib, port
        try:
            self.account = check_account(port, ib.managedAccounts(), os.getenv("IB_ACCOUNT", "").strip())
        except AccountRefused:
            ib.disconnect()
            raise

    def execute(self, symbol: str, quotes: Sequence[Quote], quantities: Sequence[int], contracts: int) -> Fill:
        """One all-or-none combo limit order. Anything unfilled after the wait is cancelled."""
        from ib_async import ComboLeg, Contract, LimitOrder, Option

        check_account(self.port, self.ib.managedAccounts(), self.account)
        options = [Option(symbol, q.expiration.strftime("%Y%m%d"), q.strike, q.right, "SMART", currency="USD")
                   for q in quotes]
        self.ib.qualifyContracts(*options)
        if not all(o.conId for o in options):
            return Fill(0, 0.0, 0.0, "IBKR does not recognise a contract")
        combo = Contract(symbol=symbol, secType="BAG", exchange="SMART", currency="USD", comboLegs=[
            ComboLeg(conId=o.conId, ratio=abs(n), action="BUY" if n > 0 else "SELL", exchange="SMART")
            for o, n in zip(options, quantities, strict=True)])
        # Buying a combo at a negative price means receiving a credit.
        limit = round(-net_cash(quotes, quantities, self.slippage), 2)
        order = LimitOrder("BUY", contracts, limit, account=self.account, tif="DAY", allOrNone=True)
        trade = self.ib.placeOrder(combo, order)
        for _ in range(self.wait_seconds):
            self.ib.sleep(1)
            if trade.isDone():
                break
        if not trade.isDone():
            self.ib.cancelOrder(order)
            self.ib.sleep(3)
        if int(trade.orderStatus.filled) != contracts:
            return Fill(0, 0.0, 0.0, f"Not filled: {trade.orderStatus.status}")
        self.ib.sleep(1)  # commission reports arrive after the fill
        paid = sum(f.commissionReport.commission for f in trade.fills if f.commissionReport)
        return Fill(contracts, -float(trade.orderStatus.avgFillPrice), float(paid))
