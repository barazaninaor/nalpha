# Database design

PostgreSQL on Neon, in a project used only by Nalpha. Twenty tables.

## What deliberately has no table

| Data | Why not |
|---|---|
| Daily price bars | Re-downloaded in one request per cycle. Storing them means maintaining split and dividend adjustments |
| Option chains of the whole universe | Large, stale within minutes. Only SPY is kept, see `option_prices`. The quotes a trade used are stored with its order |
| The symbol universe and all thresholds | Configuration, versioned in git (`strategy.yaml`) |
| One table per agent | Agents share one report shape, so they share one table |
| Portfolio totals and win rates | Calculated from positions and snapshots, so they cannot drift |

## Tables

| Table | One row is | Why it must be stored |
|---|---|---|
| `users` | a person who can log in | Authentication |
| `system_state` | the single control row | Manual halt, starting capital, cash |
| `iv_history` | implied volatility for a symbol on a day | IV Rank needs a year of it, and it cannot be re-downloaded for free |
| `option_prices` | real SPY quotes for one expiration on a day | Shows what the market really pays, against the modelled backtest. Free history does not exist. About 15 MB a year |
| `cycles` | one run of the engine | Audit trail, and a lock against two runs at once |
| `agent_reports` | one agent's verdict on one subject in a cycle | Explains every decision |
| `positions` | one options trade from open to close | The portfolio |
| `position_legs` | one contract in a position | Needed to value and close it |
| `holdings` | one index fund in the base, with its shares | The base under the option trades |
| `orders` | one open, close or roll with its fill, or a fund bought or sold | Money trail |
| `equity_snapshots` | portfolio value and Greeks on a day | Equity curve and drawdown |
| `screener_rows` | one symbol of the Screener page | Slow daily measurements and the newest price are kept apart, so a price update is light |
| `feed_rows` | the newest account totals and option quotes from TWS, and what the site asked for | The cloud and the home computer meet only here |
| `order_tickets` | one order the owner approved on the site, with its status | Kept apart from the bot's own `orders` |
| `executions` | one fill in the owner's IBKR account | TWS shows only the fills of the same day |
| `journal` | a trade the owner wrote down by hand or from a picture | Trades that did not reach the site through TWS |
| `trade_notes` | the owner's note about one transaction | The reason behind a decision cannot be found later |
| `watchlists` | the owner's named lists | A list kept in the browser is lost with it |
| `watch_items` | one symbol in one list: note, number to wait for, day added | The reason for watching a symbol is forgotten |
| `owner_snapshots` | the owner's account value on a day | Returns over time. IBKR does not send the past |
| `trial_trades` | one day of the live bot trial: traded or skipped, and why | Keeps the trial apart from the portfolio |
| `backtest_runs` | one backtest with parameters and results | Reproducible research |

```
cycles 1──* agent_reports
cycles 1──* orders *──1 positions 1──* position_legs
```

## Rules

- `option_prices` is overwritten by each run, so the last run of the day stays. It covers expirations nearest to 1, 7, 14, 30 and 45 days.
- `iv_history` is keyed by (`symbol`, `day`) and `equity_snapshots` by `day`: re-running a day updates rather than duplicates.
- A partial unique index allows only one `cycles` row with status `running`.
- Agent details are JSONB because each agent measures different things. Anything filtered or summed is a real column.
- Money is `NUMERIC`, not floating point.
- Sign convention everywhere: a leg quantity is positive when long and negative when short; cash is positive when received.
