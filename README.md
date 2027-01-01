# Nalpha

A desk for one options trader, and next to it an automated trading system with virtual money. The system follows Option Alpha's method of selling options when implied volatility is high, always with a defined maximum loss, and uses swing-trading chart analysis to forecast direction.

Site: https://barazaninaor.github.io/nalpha/ (login required)

> A research tool, not investment advice. **In the backtest the current method earned 10.6% a year with about half of SPY's volatility, but it lost a little in falling months and has not been through a crash.** See below.

## The Owner's Tools

| Page | What it is for |
|---|---|
| Dashboard | The day at a glance: account, trades that need attention, symbols to check |
| Portfolio | Positions from IBKR with Greeks, chances, risk limits, market tests, returns against SPY, and results of closed trades |
| Transactions | Every trade once: from IBKR, from this site, from a picture or by hand, with notes |
| Screener, Calculator | Finding a trade and measuring it before it is sent |

IBKR data arrives only while TWS and `nalpha-live.bat` run on the owner's computer. TWS shows only the fills of the same day, so run it once on every trading day. Returns are counted from the first day it ran. The bots have their own portfolio and transactions, and never mix with these.

## How it works

The system runs about every 30 minutes in New York market hours. Up to 80% of the portfolio is a base of stocks, bonds and gold (SPY, TLT, GLD). A fund below its 200-day average is sold. On top of it the system only sells premium: bull puts when bullish, bear calls when bearish and both the market and the symbol are below their 200-day averages, and cash otherwise or when IV Rank is below 50. It scans 151 symbols with actively traded options.

| Agent | Job |
|---|---|
| Screener | Finds liquid symbols, measures IV Rank, avoids earnings |
| Technical Analyst | Measures trend, levels, breakouts, gaps and volume, and reports 26 ChartSchool rules |
| Analyst | Turns those into a bullish, bearish or neutral forecast |
| Strategist | Picks a defined-risk structure and prices it on real quotes |
| Risk Manager | Sizes the trade or vetoes it. Nothing can overrule a veto |
| Allocator | Keeps the base of funds, once a month, without borrowing |
| Position Manager | Stops losses, exits on time, rolls or settles open trades |
| Market Regime | Names the environment: rising or falling, calm or nervous. Informs only |
| Strategy Validator | Judges backtests independently and can reject them |
| Portfolio Manager | Runs the day in order and gives the final go-ahead |

Decisions are plain rules, all in [`backend/config/strategy.yaml`](backend/config/strategy.yaml). Every decision is stored with its reasons.

## Your own trades: the Screener

The Screener page is for decisions you make yourself. The system does not act on it. You can send your own orders from it, but only to one IBKR paper account.

- **489 symbols** with price, day change, option liquidity, beta, IV Rank, RSI, a count of 26 technical rules, returns, and earnings and ex-dividend dates. Filters, presets, and sorting by any column.
- **Watchlists:** several named lists, saved in the account. Each symbol can have a note and a number to wait for (IV Rank, price or RSI). The Dashboard shows which symbols reached theirs.
- **Three checklists** on top, one per course track: understand the trade, enter it in seven steps, manage and exit. Select a symbol and the steps that data can answer are filled in.
- **Calculator window:** click a symbol to open it. Enter your portfolio and a trade. It fills in real option prices and shows the largest position, the chances, the average result after costs, and what fails. The math is tested in `frontend/tests`.
- **Charts and direction** in the same window: a weekly and a daily chart, and a reading of the trend, momentum and volume. It describes the chart. In the backtests such tools did not forecast direction.
- **From IBKR:** with `nalpha-live.bat` running, the window fills in cash, portfolio size, prices and Greeks. A TWS screenshot also works: drop it on the window or paste it. A picture of an order fills in the strategy, expiration, strikes, prices and contracts. The picture is read inside the browser and never uploaded.
- **Orders:** the Transmit button sends the order shown above it. Only new trades with a limited loss, or orders that close what the account holds (from Portfolio). Only limit orders, and only to the paper account in `IB_ACCOUNT`.
- The system itself still trades only the 151 symbols of `strategy.yaml`. The other 338 are in [`backend/config/symbols.yaml`](backend/config/symbols.yaml). No backtest covers them, and leveraged and volatility funds do not suit its rules.
- IV Rank needs 200 days of IV history. A symbol without it shows an empty cell until IBKR has been connected once.

**Prices.** In the cloud they come from Yahoo, about 15 minutes late. With TWS open on your computer, double-click `nalpha-live.bat`. It loads missing IV history, answers the Calculator window, and sends the orders you approved on the site. If the login has a live data subscription and is not used elsewhere at the same time, it also brings live prices every 15 minutes. Otherwise the Yahoo prices stay, because IBKR's free prices are just as late.

## Backtest, January 2023 to December 2026

| Experiment | Validator | Trades | Win rate | Return | Worst drawdown | Volatility | Falling months |
|---|---|---|---|---|---|---|---|
| Current method | Supported | 343 | 86.3% | +49.3% | 7.4% | 8.3% | -0.79% |
| Current method, original 37 symbols | Unproven | 155 | 85.8% | +35.6% | 7.2% | 7.4% | -0.87% |
| Current method, no base | Unproven | 426 | 85.7% | +19.0% | 7.0% | 5.4% | +0.23% |
| Current method, no stop loss | Supported | 339 | 86.7% | +55.2% | 7.2% | 8.3% | -0.68% |
| 45 days, half profit | Unproven | 391 | 82.1% | +30.9% | 8.2% | 8.5% | -1.03% |
| 45 days, half profit, no base | Unproven | 426 | 82.2% | +3.9% | 7.0% | 4.9% | -0.14% |
| Base only | Unproven | 0 |  | +27.0% | 7.4% | 6.2% | -0.97% |
| Base only, no trend rule | Unproven | 0 |  | +44.1% | 8.0% | 8.0% | -1.14% |
| Current method, one new trade a day | Supported | 288 | 86.5% | +51.0% | 6.4% | 8.2% | -0.70% |
| Current method, half size | Unproven | 337 | 84.6% | +32.8% | 7.3% | 7.4% | -0.99% |
| Current method, tighter group limit | Unproven | 337 | 85.5% | +45.6% | 7.4% | 8.2% | -0.88% |
| Current method, held until 1 day left | Unproven | 304 | 84.9% | +31.9% | 9.3% | 8.5% | -1.01% |
| Current method, paying the full spread | Unproven | 334 | 85.0% | +44.0% | 7.4% | 8.3% | -0.90% |
| First method | Rejected | 460 | 56.3% | -10.6% | 16.7% | 8.0% | -0.89% |
| First method, no stop loss | Rejected | 436 | 63.3% | -1.2% | 14.6% | 7.9% | -0.29% |
| First method, no limit on buying | Unproven | 745 | 53.2% | +15.0% | 12.4% | 9.4% | -0.42% |
| Sell premium only | Rejected | 278 | 67.3% | -8.6% | 12.4% | 6.6% | -0.35% |
| Sell premium only, from IV Rank 30 | Rejected | 282 | 61.0% | -14.5% | 16.5% | 7.3% | -0.70% |
| First method, ETFs only | Rejected | 437 | 57.7% | -3.3% | 11.6% | 7.6% | -0.41% |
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
| Bull put only, wide | Unproven | 374 | 82.1% | +6.7% | 9.0% | 5.5% | -0.15% |
| Bear call only, wide | Rejected | 362 | 79.3% | -9.3% | 10.8% | 3.3% | +0.37% |
| Bull put and bear call, wide | Rejected | 679 | 80.4% | -5.1% | 8.4% | 5.2% | +0.01% |
| Bull put and iron condor, wide | Unproven | 532 | 80.5% | +11.1% | 13.1% | 7.8% | +0.01% |
| Bull put, bear call and condor, wide | Rejected | 729 | 80.8% | -1.5% | 12.3% | 7.6% | +0.03% |
| Bull put, bear call when market falling | Unproven | 434 | 82.0% | +3.4% | 6.0% | 4.7% | -0.12% |
| Bear call only when market falling | Rejected | 80 | 83.8% | -1.3% | 5.1% | 1.7% | +0.10% |
| Bull put, bear call when symbol falling | Rejected | 634 | 81.2% | -1.4% | 6.3% | 5.0% | -0.01% |
| Bear call only when symbol falling | Rejected | 296 | 80.4% | -7.9% | 9.4% | 2.9% | +0.26% |
| Bear call only when both falling | Rejected | 72 | 84.7% | -0.8% | 4.4% | 1.6% | +0.10% |
| No base, 25 days | Unproven | 514 | 88.5% | +3.8% | 8.7% | 5.3% | -0.01% |
| No base, 30 delta exit | Rejected | 465 | 68.4% | -3.5% | 6.7% | 2.9% | -0.24% |
| No base, 25 days and 30 delta exit | Unproven | 554 | 70.9% | +0.5% | 5.0% | 2.8% | -0.06% |
| No base, 25 days, 30 delta exit, no profit target | Unproven | 474 | 64.8% | +7.9% | 4.8% | 3.2% | +0.05% |
| With base, 25 days and 30 delta exit | Unproven | 529 | 71.6% | +29.7% | 8.0% | 7.5% | -1.02% |
| With base, 25 days, 30 delta exit, no profit target | Unproven | 389 | 66.8% | +38.8% | 6.2% | 7.5% | -0.94% |
| *Holding SPY* | | | | *+102%* | *18.8%* | *15.5%* | *-2.32%* |

Falling months is the average monthly result when SPY fell. Idle cash earns nothing here.

How to read it:

- **The current method (25 days, stop loss only) is the first one the validator supports.** It also earned 8.0% to 11.7% in 13 nearby tests: other strikes, stops and dates, half of the symbols, and double or triple costs. Leaving early hurt every time.
- **A worse drawdown than 7.4% is likely.** With the same days in another order, 1 case in 20 fell 16% or more, which would also trigger the 15% halt. The longest wait for a new high was 219 days, and 2023 earned only 3.6%.
- The options and the base are partly linked (correlation 0.37) and both lost on 21% of days.
- Ten single changes were chosen before testing and run from three start dates: a volatility limit of 20 or 25, a rising 10-day market average, a higher minimum credit, holding longer, half size with 3 or 6 trades a day, one trade a day, a tighter group limit, and paying the full spread. None improved the method in all three, so the rules did not change. With the full spread it still earned 9.4% to 10.1% a year.
- It has not been through a crash. The same trade on S&P 500 options alone, modelled from VIX, lost 11% in 2020 and 7% in 2022, and earned 4.2% a year since 2016. It was chosen after many tests, so expect less than the table shows.
- More than half of the current method's return comes from the base. The options added about 4.4% a year and raised volatility from 6.2% to 8.3%.
- Bear calls lost money in every version, over a period when the market mostly rose. Waiting for a falling market and symbol removed most of that loss. Wide bull puts and wide iron condors made money. More symbols meant more trades, not better ones.
- "First method" is the system before December 2026. All rows except the current and wide ones build on it.
- Prices and implied volatility are real. Option quotes are **modelled**, so this is evidence, not proof.
- Results are fragile. One small rule (a symbol closed today waits until tomorrow) moved the full system from -5.8% to +7.7% in an earlier version. Differences of this size between rows mean little.
- The direction forecast showed no predictive power. Over 21,003 samples of 151 symbols since 2021, prices were higher after 20 days in 54.0% of bullish, 55.0% of neutral and 54.9% of bearish forecasts.
- The Strategy Validator is independent and accepts a result only if it is profitable after costs, in both halves, over 100 or more trades, unlikely to be luck (t of 3), not carried by a few trades, never halted, and better than SPY for its risk.
- Two errors in the expected-value formula were found and fixed: it ignored interest, and it mistook volatility skew for profit. Thresholds were not tuned.

## Option Alpha's example bots, April 2023 to December 2026

One contract per trade on 15-minute S&P 500 and VIX1D prices, with modelled option quotes. Rules: [optionalpha.com/examples](https://optionalpha.com/examples). Nalpha does not trade them, except for the trial below.

| Bot | Validator | Trades | Win rate | Result | Worst drawdown |
|---|---|---|---|---|---|
| WiFly 1DTE $60 Wide | Rejected | 592 | 63.9% | -$19,516 | $32,647 |
| Opening Range Breakout | Unproven | 574 | 90.8% | +$1,169 | $8,038 |
| 1:45pm Sandwich | Supported | 789 | 47.3% | +$20,865 | $3,357 |
| 1:45pm Sandwich, filtered | Supported | 413 | 56.4% | +$21,622 | $1,806 |
| Flat Flyer | Rejected | 713 | 21.5% | -$10,935 | $12,588 |

**Live trial since 28 December 2026:** the filtered Sandwich trades one contract a day with virtual money. It has its own record and never touches the portfolio. It stays out on Wednesdays, when VIX is above 20, when the S&P 500 is below its 10-day average, and when the credit is below 95% of the risk. In the backtest it was almost unrelated to the main method (correlation 0.07), which is the reason to try it.

- Free quotes leave out strikes that end in 5. Two of the four prices are therefore estimated from the real quotes on both sides.
- Free quotes are about 15 minutes old, so it looks from 2:00pm to see the market of 1:45pm. The free servers may miss a day.
- Entering 15 to 45 minutes later cut the modelled profit by about 30% to 55%, so a late start matters.
- It will be judged after 100 trades, about a year. Fewer cannot tell skill from luck.

The price model was compared with a backtest that Option Alpha published for a filtered version of the 1:45pm Sandwich. Win rate and average win and loss were close, but the model earned about 50% too much. Read the results above with that in mind.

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
