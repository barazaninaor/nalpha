# Nalpha

An automated options trading system with virtual money. It follows Option Alpha's method (sell options when implied volatility is high, buy when it is low, always with a defined maximum loss) and uses swing-trading chart analysis to forecast direction.

Site: https://barazaninaor.github.io/nalpha/ (login required)

> A research tool, not investment advice. **In the current backtest the full system loses money.** See below.

## How it works

The system runs about every 30 minutes in New York market hours. Selling premium comes first: all bought trades together may risk at most 2% of the portfolio.

| Agent | Job |
|---|---|
| Screener | Finds liquid symbols, measures IV Rank, avoids earnings |
| Technical Analyst | Measures trend, levels, breakouts, gaps and volume, and reports 26 ChartSchool rules |
| Analyst | Turns those into a bullish, bearish or neutral forecast |
| Strategist | Picks one of seven defined-risk structures and prices it on real quotes |
| Risk Manager | Sizes the trade or vetoes it. Nothing can overrule a veto |
| Position Manager | Takes profit, stops losses, exits on time, rolls or settles open trades |
| Market Regime | Names the environment: rising or falling, calm or nervous. Informs only |
| Strategy Validator | Judges backtests independently and can reject them |
| Portfolio Manager | Runs the day in order and gives the final go-ahead |

Decisions are plain rules, all in [`backend/config/strategy.yaml`](backend/config/strategy.yaml). Every decision is stored with its reasons.

## Backtest, January 2023 to December 2026

| Experiment | Validator | Trades | Win rate | Return | Worst drawdown | Volatility | Falling months |
|---|---|---|---|---|---|---|---|
| Full system | Rejected | 460 | 56.3% | -10.6% | 16.7% | 8.0% | -0.89% |
| Full system, no stop loss | Rejected | 436 | 63.3% | -1.2% | 14.6% | 7.9% | -0.29% |
| Full system, no limit on buying | Unproven | 745 | 53.2% | +15.0% | 12.4% | 9.4% | -0.42% |
| Sell premium only | Rejected | 278 | 67.3% | -8.6% | 12.4% | 6.6% | -0.35% |
| Sell premium only, from IV Rank 30 | Rejected | 280 | 61.1% | -14.5% | 16.5% | 7.2% | -0.64% |
| Full system, ETFs only | Rejected | 437 | 57.7% | -3.3% | 11.6% | 7.6% | -0.41% |
| No direction forecast | Rejected | 261 | 61.3% | -10.7% | 18.1% | 8.8% | -0.36% |
| Iron condor, any IV Rank | Rejected | 372 | 63.4% | -14.3% | 19.1% | 8.1% | -0.35% |
| Only short put spread | Rejected | 156 | 74.4% | -1.1% | 8.5% | 5.2% | -0.19% |
| Only short call spread | Rejected | 90 | 54.4% | -14.8% | 16.2% | 4.3% | -0.18% |
| Only iron condor | Rejected | 62 | 75.8% | +0.0% | 4.6% | 2.7% | -0.05% |
| Only iron butterfly | Unproven | 54 | 64.8% | +7.4% | 8.2% | 6.0% | +0.19% |
| Only call debit spread | Unproven | 254 | 48.4% | +15.4% | 4.9% | 5.1% | -0.86% |
| Only put debit spread | Rejected | 129 | 37.2% | -9.0% | 13.5% | 3.9% | +0.66% |
| Only calendar | Rejected | 36 | 63.9% | -0.6% | 2.7% | 1.1% | +0.08% |
| Bull put and bull call | Unproven | 372 | 57.3% | +12.2% | 10.1% | 6.6% | -1.07% |
| Bull put and bull call, charts agree | Unproven | 272 | 53.3% | +1.2% | 9.6% | 5.9% | -1.46% |
| Bull put and bull call, on dips | Unproven | 141 | 54.6% | +4.6% | 6.5% | 4.2% | -0.77% |
| Bull put, bull call and bear call | Rejected | 477 | 56.0% | -2.4% | 11.9% | 7.4% | -1.15% |
| Bull put, bull call and bear call, charts agree | Rejected | 298 | 54.7% | -5.8% | 11.6% | 6.2% | -1.37% |
| Wide bull put, 16 delta | Unproven | 175 | 85.1% | +4.5% | 5.3% | 3.4% | +0.06% |
| Wide bull put and bull call | Unproven | 397 | 62.2% | +14.5% | 8.9% | 6.1% | -0.97% |
| *Holding SPY* | | | | *+102%* | *18.8%* | *15.5%* | *-2.32%* |

Falling months is the average monthly result when SPY fell. Idle cash earns nothing here.

How to read it:

- Prices and implied volatility are real. Option quotes are **modelled**, so this is evidence, not proof.
- Results are fragile. One small rule (a symbol closed today waits until tomorrow) moved the full system from -5.8% to +7.7% in an earlier version. Differences of this size between rows mean little.
- The direction forecast showed no predictive power: over 10,469 samples its correlation with the next 20 days' return was -0.03.
- The Strategy Validator is independent and accepts a result only if it is profitable after costs, in both halves, over 100 or more trades, unlikely to be luck (t of 3), not carried by a few trades, never halted, and better than SPY for its risk.
- Two errors in the expected-value formula were found and fixed: it ignored interest, and it mistook volatility skew for profit. Thresholds were not tuned.

## Option Alpha's example bots, April 2023 to December 2026

One contract per trade on 15-minute S&P 500 and VIX1D prices, with modelled option quotes. Rules: [optionalpha.com/examples](https://optionalpha.com/examples). Nalpha does not trade them.

| Bot | Validator | Trades | Win rate | Result | Worst drawdown |
|---|---|---|---|---|---|
| WiFly 1DTE $60 Wide | Rejected | 592 | 63.9% | -$19,516 | $32,647 |
| Opening Range Breakout | Unproven | 574 | 90.8% | +$1,169 | $8,038 |
| 1:45pm Sandwich | Supported | 789 | 47.3% | +$20,865 | $3,357 |
| Flat Flyer | Rejected | 713 | 21.5% | -$10,935 | $12,588 |

Overnight Gamma Scalper needs historical open interest and was not tested.

## Run it locally

```
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m nalpha.cli init-db
.venv/Scripts/python -m nalpha.cli set-login <email>
.venv/Scripts/python -m uvicorn nalpha.api.main:app --port 8000

cd frontend
npm ci
npm run dev
```

Copy `.env.example` to `.env` first. Tests: `pytest` in `backend`.

More: [product requirements](docs/PRD.md), [database](docs/DATABASE.md), [deployment](docs/DEPLOYMENT.md).
