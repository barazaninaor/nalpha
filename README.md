# Nalpha

An automated options trading system with virtual money. It follows Option Alpha's method (sell options when implied volatility is high, buy when it is low, always with a defined maximum loss) and uses swing-trading chart analysis to forecast direction.

Site: https://barazaninaor.github.io/nalpha/ (login required)

> A research tool, not investment advice. **In the current backtest the full system loses money.** See below.

## How a day works

| Agent | Job |
|---|---|
| Screener | Finds liquid symbols, measures IV rank, avoids earnings |
| Technical Analyst | Measures trend, levels, breakouts, gaps and volume |
| Analyst | Turns those into a bullish, bearish or neutral forecast |
| Strategist | Picks one of seven defined-risk structures and prices it on real quotes |
| Risk Manager | Sizes the trade or vetoes it. Nothing can overrule a veto |
| Position Manager | Takes profit, exits on time, rolls or settles open trades |
| Portfolio Manager | Runs the day in order and gives the final go-ahead |

Decisions are plain rules, all in [`backend/config/strategy.yaml`](backend/config/strategy.yaml). Every decision is stored with its reasons.

## Backtest, January 2023 to December 2026

| Experiment | Trades | Win rate | Return | Worst drawdown |
|---|---|---|---|---|
| Full system | 577 | 51.8% | -5.8% | 17.6% |
| Full system, ETFs only | 542 | 51.3% | -17.0% | 17.3% |
| No direction forecast | 269 | 60.6% | -6.3% | 16.8% |
| Iron condor, any IV rank | 515 | 63.7% | -14.6% | 18.5% |
| Only short put spread | 152 | 73.7% | -0.8% | 8.6% |
| Only short call spread | 83 | 51.8% | -15.8% | 17.0% |
| Only iron condor | 62 | 79.0% | +1.6% | 4.6% |
| Only iron butterfly | 54 | 66.7% | +13.7% | 7.9% |
| Only call debit spread | 226 | 55.3% | +23.9% | 6.0% |
| Only put debit spread | 118 | 43.2% | -7.6% | 12.9% |
| Only calendar | 36 | 63.9% | -0.6% | 2.7% |
| *Holding SPY* | | | *+102%* | |

How to read it:

- Prices and implied volatility are real. Option quotes are **modelled**, so this is evidence, not proof.
- The direction forecast showed no predictive power: over 10,469 samples its correlation with the next 20 days' return was -0.03.
- The rows that made money are bullish or neutral trades in a strong bull market, some with few trades. Picking them now would be hindsight.
- Two errors in the expected-value formula were found and fixed between runs: it ignored interest, and it mistook volatility skew for profit. Thresholds were not tuned.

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
