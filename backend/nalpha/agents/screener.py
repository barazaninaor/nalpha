"""Screener: which symbols deserve attention today."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from nalpha.data.market import Market
from nalpha.domain import Report
from nalpha.quant import volatility


class LiquidityFilter:
    """Option Alpha step 2. Option-level liquidity is checked later, contract by contract."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def problem(self, price: float, average_volume: float) -> str | None:
        if price < self.config["min_price"]:
            return f"Price ${price:.2f} is below ${self.config['min_price']}"
        if average_volume < self.config["min_avg_volume"]:
            return f"Average volume {average_volume:,.0f} is below {self.config['min_avg_volume']:,}"
        return None


class EventFilter:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def problem(self, earnings: date | None, planned_exit: date) -> str | None:
        if self.enabled and earnings and earnings <= planned_exit:
            return f"Earnings on {earnings} fall inside the planned trade"
        return None


class Screener:
    name = "screener"

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config["screener"]
        self.sell_at = config["strategist"]["iv_rank_sell"]
        self.buys = config["strategist"].get("buy_premium", True)
        credit = config["strategist"]["dte"]["credit"]
        self.holding_days = credit["target"] - config["management"]["exit_dte"]
        self.liquidity = LiquidityFilter(self.config)
        self.event_filter = EventFilter(self.config["earnings_blackout"])

    def review(self, market: Market, symbol: str, kind: str) -> Report:
        def reject(reason: str, **details: Any) -> Report:
            return Report(self.name, "rejected", symbol, None, [reason], details)

        bars = market.bars(symbol)
        if bars is None or len(bars) < 252:
            return reject("Less than one year of price history")
        price = float(bars.close[-1])
        volume = float(bars.volume[-self.config["avg_volume_days"]:].mean())
        if problem := self.liquidity.problem(price, volume):
            return reject(problem)
        history = market.iv_history(symbol)
        if len(history) < self.config["min_iv_history_days"]:
            return reject(f"Only {len(history)} days of IV history")
        iv = market.iv(symbol)
        if iv is None:
            return reject("No reliable implied volatility today")

        rank = volatility.iv_rank(history, iv)
        realized = volatility.realized_vol(bars.close) or iv
        ratio = iv / realized if realized > 0 else 1.0
        details = {"price": round(price, 2), "avg_volume": round(volume), "iv": round(iv, 4),
                   "iv_rank": round(rank, 1), "hv20": round(realized, 4), "iv_hv_ratio": round(ratio, 2)}
        if kind == "stock":
            planned_exit = market.today + timedelta(days=self.holding_days)
            earnings = market.events(symbol).earnings
            details["earnings"] = earnings.isoformat() if earnings else None
            if problem := self.event_filter.problem(earnings, planned_exit):
                return reject(problem, **details)

        if rank < self.sell_at and not self.buys:
            return reject(f"IV Rank {rank:.0f} is below {self.sell_at}, too low to sell premium", **details)
        if rank >= self.sell_at:
            score = rank + 50 * min(max(ratio - 1, -1), 1)
            reason = f"IV Rank {rank:.0f}: options are expensive for this symbol, look to sell"
        else:
            score = (50 - rank) * 0.8
            reason = f"IV Rank {rank:.0f}: options are cheap for this symbol, look to buy"
        score += 2 if kind == "etf" else 0  # Option Alpha: an ETF wins when all else is equal
        return Report(self.name, "candidate", symbol, round(score, 1),
                      [reason, f"IV is {ratio:.2f}x realised volatility"], details)
