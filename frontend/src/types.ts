export type Leg = { right: 'C' | 'P'; strike: number; expiration: string; quantity: number }

export type Position = {
  id: number; symbol: string; group: string; strategy: string; side: 'long' | 'short'; direction: string; status: string
  contracts: number; opened_on: string; closed_on: string | null; expiration: string; days_left: number | null
  open_cash: number; mark: number; risk: number; max_profit: number; take_profit: number | null; stop_loss: number | null; pop: number; entry_spot: number; spot: number
  iv_rank: number; score: number; rolls: number; exit_reason: string | null; pnl: number; legs: Leg[]
}

export type Fund = { symbol: string; shares: number; price: number; value: number; share_pct: number; pnl: number; rebalanced_on: string }

export type Summary = {
  trades: number; pnl: number; win_rate: number; predicted_pop: number; average_win: number
  average_loss: number; profit_factor: number | null; average_days: number
}

export type Validation = { verdict: 'supported' | 'unproven' | 'rejected'; checks: { name: string; passed: boolean; note: string }[] }

export type BotRun = {
  id: number; name: string
  results: {
    start: string; end: string; plan: string; trades: number; sessions: number; win_rate: number; pnl: number; average_pnl: number
    average_credit: number; average_risk: number; return_on_risk_pct: number; profit_factor: number | null; max_drawdown: number
    validation: Validation; curve: { day: string; pnl: number }[]
  }
}

export type TrialDay = {
  day: string; status: 'open' | 'closed' | 'skipped'; decided_at: string; reason: string | null; spot: number; vix: number
  credit: number; risk: number | null; close: number | null; pnl: number | null
  legs: { right: 'C' | 'P'; strike: number; quantity: number; bid: number; ask: number; estimated: boolean }[]
}

export type Trial = {
  days: number; trades: number; pnl: number; win_rate: number | null; average_credit: number | null; rows: TrialDay[]
}

export type Performance = {
  by_regime?: Record<string, Summary>
  overall: Summary | null
  by_strategy: Record<string, Summary>
  by_group: Record<string, Summary>
  by_direction: Record<string, Summary>
  forecast: { calls: number; correct_pct: number } | null
}

export type CurvePoint = { day: string; nalpha: number; spy: number | null }

export type Cycle = {
  id: number; day: string; status: string; trigger: string; broker: string; market_open: boolean | null
  started_at: string; finished_at: string | null; error: string | null
  summary: { opened?: number; closed?: number; rolled?: number; candidates?: number; vetoed?: number; method?: string }
}

export type DashboardData = {
  equity: number; cash: number; starting_cash: number; return_pct: number; drawdown_pct: number; halted: boolean
  open_positions: number; risk: number; risk_pct: number; delta_pct: number; theta: number; vega: number
  limits: Record<string, number>; curve: CurvePoint[]; last_cycle: Cycle | null
}

export type Report = {
  id: number; agent: string; symbol: string | null; verdict: string; score: number | null
  reasons: string[]; details: Record<string, unknown>
}

export type ScannerRow = { symbol: string; group: string | null; agents: Record<string, Report> }

export type CurveMetrics = {
  total_return_pct: number; cagr_pct: number; max_drawdown_pct: number; volatility_pct: number; sharpe: number
}

export type Spell = { start: string; end: string; recovered: boolean; days: number; depth_pct: number }
export type WorstPeriod = { end: string; nalpha_pct: number; spy_pct: number }
type Sides = { options: number; base: number }

export type RiskReport = {
  worst: { day: WorstPeriod; week: WorstPeriod; month: WorstPeriod }
  under_water: { deepest?: Spell; longest?: Spell }
  reordered: { typical_pct: number; bad_pct: number; simulations: number }
  parts: { profit: Sides; volatility_pct: Sides; correlation: number | null; both_lost_pct: number }
  years: { year: number; nalpha_pct: number; spy_pct: number; trades: number }[]
  days_with_entries_pct: number
}

export type BacktestRun = {
  id: number; name: string; created_at: string
  results: {
    start: string; end: string; metrics: CurveMetrics; benchmark: CurveMetrics; first_half: CurveMetrics
    second_half: CurveMetrics; average_risk_pct: number; open_at_end: number; halted_on: string | null; performance: Performance; validation: Validation
    falling_months?: { months: number; average_pct: number; market_pct: number; winning_pct: number }
    risk_report?: RiskReport
    curve: CurvePoint[]; caveats: string[]
  }
}

export type ScreenerRow = {
  symbol: string; name: string; group: string; kind: string; bot: boolean
  last: number | null; today_pct: number | null; month: number[]
  liquidity: number | null; spread_pct: number | null; beta: number | null; iv: number | null; realized?: number | null; iv_rank: number | null
  rsi: number | null; techs: [number, number, number] | null
  m3: number | null; m6: number | null; m12: number | null; range52: number | null
  earnings: string | null; ex_dividend: string | null
}
export type ScreenerData = { updated_at: string | null; source: 'yahoo' | 'ibkr' | null; rows: ScreenerRow[] }

export type Picture = {
  candles: [day: string, open: number, high: number, low: number, close: number, volume: number][]
  sma50: (number | null)[]; sma200: (number | null)[]; levels: ['Support' | 'Resistance', number][]
}
export type Reading = {
  verdict: string; lean: number; swing: number; chart: number; atr_pct: number; relative_volume: number
  signals: { name: string; value: number; note: string }[]; families: { name: string; value: number; note: string }[]
}
export type ChartData = { daily: Picture; weekly: Picture; reading: Reading | null }

export type OwnLeg = { right: 'C' | 'P' | ''; strike: number; quantity: number; price: number | null }
type AllGreeks = { delta: number; gamma: number; theta: number; vega: number }
export type OwnPosition = {
  symbol: string; expiration: string | null; days: number | null; strategy: string; contracts: number; spot: number | null
  legs: (OwnLeg & { value: number; pnl: number; iv?: number } & Partial<AllGreeks>)[]
  opened_for: number; value: number; pnl: number; max_profit: number | null; max_loss: number | null; covered: boolean
  break_evens: number[]; chance: number | null; greeks: AllGreeks | null; earnings: string | null; alerts: { kind: 'risk' | 'profit' | 'time'; text: string }[]
}
export type OwnSummary = {
  trades: number; pnl: number; fees: number; win_rate: number; average: number; average_win: number; average_loss: number
  profit_factor: number | null; average_days: number
}
export type OwnTrade = {
  symbol: string; expiration: string | null; strategy: string; contracts: number; opened_at: string; closed_at: string | null
  reason: string; fees: number; result: number | null; risk: number | null; return_pct: number | null
}
export type OwnPortfolio = {
  connected: boolean; at: string | null
  account: { size: number; cash: number; free: number; at_risk: number; unlimited: string[]; paper: boolean } | null
  positions: OwnPosition[]; left_out: string[]
  risk: {
    gamma: number; theta: number; vega: number; delta_dollars: number; market_1pct: number; risk_pct: number; cash_pct: number
    stress: { move: number; change: number }[]; bad_day: { loss: number; beyond: number } | null
    by_symbol: { symbol: string; loss: number; pct: number }[]; limits: { one: number; all: number; cash: number }
  } | null
  returns: { curve: CurvePoint[]; periods: { name: string; pnl: number; pct: number; full: boolean }[]; drawdown_pct: number; worst_pct: number; since: string | null }
  closed: OwnTrade[]
  performance: { overall: OwnSummary | null; by_strategy: Record<string, OwnSummary>; by_symbol: Record<string, OwnSummary>; by_month: Record<string, OwnSummary> }
  differences: { symbol: string; expiration: string | null; right: string; strike: number; ibkr: number; written: number }[]
}
export type Entry = {
  symbol: string; strategy: string; closing: boolean; expiration: string; traded_on: string; contracts: number; price: number; fees: number
  legs: { right: 'C' | 'P'; side: 1 | -1; strike: number; price: number | null }[]
}
export type Transaction = {
  id: string; at: string; source: 'ibkr' | 'site' | 'screenshot' | 'manual'; status: string; confirmed: boolean
  action: '' | 'open' | 'close' | 'adjust'; symbol: string; expiration: string | null; contracts: number; strategy: string
  legs: OwnLeg[]; price: number; cash: number; fees: number; result: number | null
  context: { last: number | null; iv_rank: number | null; iv: number | null; rsi: number | null; earnings: string | null } | null
  message: string | null; cancel: boolean; entry: Entry | null; note: string
}
export type BotOrder = {
  id: number; symbol: string; kind: string; status: string; contracts: number; net: number; commission: number
  legs: { right: 'C' | 'P'; strike: number; quantity: number }[] | null; note: string | null; created_at: string
}

export type Trigger = { metric: 'iv_rank' | 'price' | 'rsi'; side: 'above' | 'below'; value: number }
export type Watched = { symbol: string; note: string; trigger: Trigger | null; added_on: string; now: number | null; met: boolean | null }
export type Watchlist = { id: string; name: string; items: Watched[] }
