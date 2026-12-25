# Nalpha: Product Requirements Document

Version 1.0, 2026-12-23. Status: approved decisions are marked **[decided]**; numbers that come from neither course are marked **[proposed]** here and in `backend/config/strategy.yaml`.

## 1. What Nalpha is

An automated options trading system built on the Option Alpha method (sell overpriced volatility, small, often, with defined risk), with direction forecasts taken from a swing trading course. It runs a full cycle every trading day: scan, analyse, propose, risk-check, execute, manage, record. Every decision is stored with its reasons.

### Goals

1. Run unattended once per trading day, without a computer at home being on.
2. **[owner]** First of all, serve the owner's own trading: support decisions, show the portfolio with its risk and returns, and record every trade. The bots are separate from it.
3. Trade a virtual portfolio at realistic prices, and be able to route the same orders to an IBKR paper account.
4. Explain every trade, and every trade that was *not* taken.
5. Use one code path for live and backtest, so a backtest tests the real system.
6. Produce evidence on whether the method makes money before any real money is considered.

### Non-goals for version 1

- Live-money trading. There is no code path to a live account.
- Undefined-risk trades: naked options, short strangles, short straddles.
- 0DTE and 1DTE bots (listed in the Option Alpha examples). They need intraday option data that free sources do not provide.
- Language models making decisions.

### An honest statement about profit

No system earns money in every market state, and this document does not promise it. What the design can do is have a *defined response* to every state (section 4), cap the loss of any single trade and of the whole portfolio, and measure results. Section 9 defines what must be true before the system is trusted further.

## 2. Decisions

| Topic | Decision |
|---|---|
| Execution **[decided]** | Internal simulator first. IBKR paper adapter behind a switch, off by default |
| Risk **[decided]** | Defined-risk option structures only. **[owner]**, December 2026: plus a base of index funds, without borrowing |
| Access **[decided]** | All data behind login. No public sign-up |
| AI **[decided]** | Deterministic agents. No language model in any decision |
| Stack **[decided]** | React + TypeScript + Vite; Python + FastAPI; PostgreSQL (Neon) |
| Hosting **[decided]** | GitHub Pages (site), Render free plan (API) |
| Scheduler | Two free starters: GitHub Actions, and a clock inside the Render web server while it is awake. Neither is guaranteed, so each covers for the other |
| Universe **[proposed]** | About 35 highly liquid US ETFs and large caps, spread over uncorrelated groups |
| Starting capital **[proposed]** | $100,000 virtual |

## 3. What is taken from each source

**Option Alpha (the trading method).** IV Rank picks the strategy. About 70% probability of profit. 30–60 days for sellers, 60–90 for buyers. 1–5% risk per trade and at most 50% of capital deployed. Early profit targets. No stop loss on defined-risk trades (**changed by the owner**: every trade also has a stop at 50% of its maximum loss). Adjustments only for a net credit, only on the untested side, never adding size. Beta-weighted, diversified portfolio. The 7-step entry checklist.

**Swing course (direction only).** Stock "identity card", trend structure, support and resistance quality, breakouts confirmed by volume, 50/200 simple moving averages, gap analysis, climax candles, weekly chart priority, completed candles only. Its execution techniques (share entries, stops, short selling) are deliberately not used.

**Where they disagree.** Option Alpha says direction carries little edge and that portfolio balance should drive it. Nalpha therefore uses direction as a *tilt*: it chooses between bullish, bearish and neutral structures, and the Risk Manager may still refuse a trade that unbalances the portfolio. The performance report measures whether the forecasts add anything (section 9).

## Goal

**[owner]**, December 2026: a steady income to live on. More than 10% a year is welcome, with no upper limit, but low volatility and results in falling markets come before beating SPY. The Backtest page checks each experiment against it: 10% a year, at most half of SPY's volatility, no average loss in falling months, and a profit in 70% of months. The last three limits are [proposed].

## The base

**[owner]**, December 2026. Up to 80% of the portfolio is SPY, TLT and GLD. Once a month each fund gets a share in inverse proportion to its 60-day volatility, and a fund below its 200-day average is sold until it recovers. Option trades may risk at most 20%, so cash always covers them. It runs in the simulator only: no share order is sent to a broker. Dividends are added to cash.

Covered calls were tested as an alternative on real funds. Since 2016, those writing calls on SPY (PBP, XYLD) earned 7-8% a year with 14% volatility and lost 2.3-2.6% in the average falling month. They are not used: calmer than SPY, but not as calm as the base. One contract on SPY also needs 100 shares, most of this portfolio.

## 4. Response to every market state

| IV Rank | Bullish | Neutral | Bearish |
|---|---|---|---|
| 50–100 | Short put spread (bull put) | Hold cash | Short call spread (bear call), only when the market and the symbol are below their 200-day averages |
| 0–50 | Hold cash | Hold cash | Hold cash |

**[owner]**, December 2026: sell premium in the forecast direction, so falling markets can pay too, and use no iron condors. The earlier method also bought spreads and calendars below IV Rank 50 and sold iron butterflies above 70. The code still supports them, and the backtests named "First method" use them.

**Universe.** 151 symbols whose options trade at least 10,000 contracts a day, plus a few ETFs from the first list that trade less. Volume was measured on one day, 23 December 2026 (`option-volume` command). Each contract is still checked for its own spread and open interest before a trade. If nothing qualifies, the system holds cash. That is a valid decision and is recorded.

| Strategy | Days to expiration | Strikes | Take profit |
|---|---|---|---|
| Short put / call spread | 18–38, target 25 | Short leg near 16 delta, wings one expected move wide | **[owner]** None. Held until 5 days before expiration, with a stop at 50% of the maximum loss |
| Iron condor | 30–60, target 45 | Short legs near 15 delta | 50% of credit |
| Iron butterfly | 30–60, target 45 | Short legs at the money | 25% of credit |
| Call / put debit spread | 60–90, target 70 | Long near 55 delta, short near 30 | 50% of max profit |
| Calendar | Front 30–45, back about 30 days later | At the money | 25% of debit |

## 5. Agents

"Agent" means an independent module with one responsibility, typed input and output, its own tests, and a stored report. All are deterministic.

```
Portfolio Manager ............ final decision, orchestration
├── Screener ................. which symbols deserve attention today
│   ├── Liquidity Filter
│   ├── Volatility Ranker .... IV Rank, IV against realised volatility
│   └── Event Filter ......... earnings
├── Technical Analyst ........ measures the chart, gives no opinion
│   ├── Trend Reader ......... swing highs/lows, 50/200 averages, weekly trend
│   ├── Levels Mapper ........ support/resistance with touch count and age
│   ├── Breakout Detector .... breakout, breakdown, retest, consolidation
│   ├── Gap Reader ........... size, direction against trend, close quality
│   └── Volume Reader ........ relative volume, climax candles
├── Analyst .................. turns measurements into a direction forecast
│   ├── Identity Profiler .... calm / normal / aggressive / speculative
│   └── Direction Forecaster . score −100..+100, confidence, top three reasons
├── Strategist ............... IV Rank × direction → structure
│   ├── Strategy Selector
│   └── Contract Builder ..... expiration, strikes, price, probability, expected value
├── Risk Manager ............. absolute veto
│   ├── Position Sizer
│   ├── Exposure Guard ....... capital, group, symbol, beta-weighted delta
│   ├── Stress Tester ........ price and volatility shocks
│   └── Circuit Breaker ...... drawdown halt, manual halt
├── Allocator ................ keeps the base of stocks, bonds and gold, once a month
├── Position Manager ......... profit target, time exit, roll, dividend risk
├── Executor ................. simulator or IBKR paper
├── Market Regime ............ names the environment, informs only
├── Strategy Validator ....... judges backtests, independent of the trading agents
└── Performance Reviewer ..... attribution, forecast accuracy, results by regime
```

Rules between agents:

1. The Portfolio Manager cannot override a Risk Manager veto. The code has no parameter for it.
2. Exits are processed before entries, and exits are never blocked by entry limits or by a halt.
3. Missing data means "no trade", never a guess.
4. The Technical Analyst reports facts and the Analyst interprets them, so each can be tested alone.
   ChartSchool's rules (`quant/indicators.py`) are reported by family and do not affect trades: on the first 37 symbols since
   2004, none forecast direction both before and after 2016. Very narrow bands were followed by larger moves in both.

### Trading cycle

Runs about every 30 minutes in New York market hours. Every run may open, close or roll. At most 3 positions open per day in total, and a symbol closed today waits until tomorrow.

1. Check that the market is open. If it is not, revalue only.
2. Load bars, IV history and events. Drop today's unfinished candle.
3. Position Manager: mark every open position; take profit, stop loss, time exit, roll or hold.
4. Screener: filter and rank the universe.
5. Technical Analyst, then Analyst, on the survivors.
6. Strategist builds one candidate trade per symbol.
7. Risk Manager sizes or rejects each, best first.
8. Executor fills approved orders.
9. Save the reports, orders, positions and equity snapshot.

## 6. Risk limits

| Limit | Value | Source |
|---|---|---|
| Risk per trade, credit | 1.5% at IV Rank 50, rising to 3% at 100 | Option Alpha 1–5% scale |
| Risk per trade, debit and calendar | 1% | Option Alpha: "1% or less" for buyers |
| Total capital at risk | 50% | Option Alpha |
| Capital at risk per correlated group | 15% | [proposed], tighter than the swing course's 30% |
| Capital at risk in all bought trades | 2% | **[owner]**: the method is selling premium |
| Stop loss | 50% of maximum loss | **[owner]** |
| Open positions per symbol | 1 | [proposed] |
| New positions per day | 3 | [proposed] |
| Beta-weighted delta | within ±40% of equity | [proposed] |
| Stress loss (−10% price, +50% IV) | at most 15% of equity | [proposed] |
| Drawdown halt | 15% from peak stops new entries | [proposed] |

## 7. Data

| Data | Source | Notes |
|---|---|---|
| Daily bars, option chains, earnings | Yahoo Finance (`yfinance`) | Free, unofficial, delayed. Its own IV figures are unreliable, so Nalpha solves IV from bid/ask |
| IV history | IBKR via TWS, read-only | 5 years daily per symbol. Backfilled once, then extended daily from the chain |
| IBKR account | TWS, paper only | Locked to one account number |

**Main data risk:** historical option quotes are not free. The backtest uses real prices and real historical IV, but option *prices* are computed from a model with an assumed skew and spread. It is evidence, not proof. The virtual portfolio, which uses real quotes, is the real test.

## 8. Architecture

```
GitHub Actions (weekdays) ──> engine ──┐
Home PC with TWS (optional) ─> engine ─┼──> Neon PostgreSQL <── FastAPI on Render <── React on GitHub Pages
```

Render cannot reach TWS on a home computer, so the site and `nalpha-live.bat` on the local machine exchange quotes and the owner's approved paper orders through the database. Database design: [DATABASE.md](DATABASE.md). Setup: [DEPLOYMENT.md](DEPLOYMENT.md).

### Security

- Login with bcrypt hashes and signed tokens. Users are created from the command line only.
- Secrets live in `.env`, Render and GitHub Secrets, never in the repository.
- The repository and its Actions logs are public, so scheduled runs print no positions or amounts.
- Orders from the site need an explicit approval, a limited loss, and a paper account. The bot never uses this path.
- The IBKR adapter refuses to work unless the port is a paper port, the account number starts with `D`, and it equals `IB_ACCOUNT`.

## 9. Success criteria

Before raising risk, or considering anything beyond paper trading:

1. At least 100 closed virtual trades over at least 6 months.
2. Profit factor above 1.2 after commissions and slippage.
3. Maximum drawdown under 15%.
4. Realised win rate within 7 points of the predicted probability of profit.
5. Bullish and bearish calls beat a coin flip. If not, the direction tilt is removed and the system trades neutral only.
6. No trade that violated a risk limit.

## 10. Roadmap

| Phase | Content | State |
|---|---|---|
| 1 | Pricing, volatility, indicators, data providers | Version 1 |
| 2 | All agents, risk limits, simulator, daily cycle | Version 1 |
| 3 | Backtest on real IV history | Version 1 |
| 4 | API, login, dashboard | Version 1 |
| 5 | Scheduled runs, 6 months of evidence | Starts after deployment |
| 6 | IBKR paper routing in daily use | Adapter in version 1, switched on by the owner |
| 7 | Short interest and squeeze signals, intraday strategies, written AI summaries | Later |

### Considered from the 14-agent design

| Idea | Decision |
|---|---|
| Independent Strategy Validator with power to reject | Added |
| Market Regime agent and results by regime | Added |
| Volatility term structure and skew from live chains | Next. Skew is already used per contract |
| Portfolio gamma, rolling walk-forward tests, experiment record with code version | Next |
| Historical option chains | Wanted, but not free |
| TimescaleDB, MLflow, Prefect, a message bus | Not needed at this size |
| LLM agents that research on their own | Rejected for now: decisions must stay deterministic |

## 11. Known limitations

- Today's universe is made of companies that did well, so the stock part of any backtest is flattered (survivorship bias).
- Yahoo can rate-limit or change without notice. A failed fetch skips that symbol for the day.
- One run per day means no reaction to intraday moves. Defined risk is what makes that acceptable.
- Early assignment is handled only by closing in-the-money short calls before a known ex-dividend date.

*This is a research tool, not investment advice.*
