# Database design

PostgreSQL on Neon, in a project used only by Nalpha. Ten tables.

## What deliberately has no table

| Data | Why not |
|---|---|
| Daily price bars | Re-downloaded in one request per cycle. Storing them means maintaining split and dividend adjustments |
| Option chains | Large, stale within minutes. The quotes a trade used are stored with its order |
| The symbol universe and all thresholds | Configuration, versioned in git (`strategy.yaml`) |
| One table per agent | Agents share one report shape, so they share one table |
| Portfolio totals and win rates | Calculated from positions and snapshots, so they cannot drift |

## Tables

| Table | One row is | Why it must be stored |
|---|---|---|
| `users` | a person who can log in | Authentication |
| `system_state` | the single control row | Manual halt, starting capital, cash |
| `iv_history` | implied volatility for a symbol on a day | IV rank needs a year of it, and it cannot be re-downloaded for free |
| `cycles` | one run of the engine | Audit trail, and a lock against two runs at once |
| `agent_reports` | one agent's verdict on one subject in a cycle | Explains every decision |
| `positions` | one options trade from open to close | The portfolio |
| `position_legs` | one contract in a position | Needed to value and close it |
| `orders` | one open, close or roll with its fill | Money trail |
| `equity_snapshots` | portfolio value and Greeks on a day | Equity curve and drawdown |
| `backtest_runs` | one backtest with parameters and results | Reproducible research |

```
cycles 1──* agent_reports
cycles 1──* orders *──1 positions 1──* position_legs
```

## Rules

- `iv_history` is keyed by (`symbol`, `day`) and `equity_snapshots` by `day`: re-running a day updates rather than duplicates.
- A partial unique index allows only one `cycles` row with status `running`.
- Agent details are JSONB because each agent measures different things. Anything filtered or summed is a real column.
- Money is `NUMERIC`, not floating point.
- Sign convention everywhere: a leg quantity is positive when long and negative when short; cash is positive when received.
