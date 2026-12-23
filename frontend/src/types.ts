export type Leg = { right: 'C' | 'P'; strike: number; expiration: string; quantity: number }

export type Position = {
  id: number; symbol: string; group: string; strategy: string; direction: string; status: string
  contracts: number; opened_on: string; closed_on: string | null; expiration: string; days_left: number | null
  open_cash: number; mark: number; risk: number; max_profit: number; pop: number; entry_spot: number; spot: number
  iv_rank: number; score: number; rolls: number; exit_reason: string | null; pnl: number; legs: Leg[]
}

export type Summary = {
  trades: number; pnl: number; win_rate: number; predicted_pop: number; average_win: number
  average_loss: number; profit_factor: number | null; average_days: number
}

export type Performance = {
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
  summary: { opened?: number; closed?: number; rolled?: number; candidates?: number; vetoed?: number }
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

export type BacktestRun = {
  id: number; name: string; created_at: string
  results: {
    start: string; end: string; metrics: CurveMetrics; benchmark: CurveMetrics; first_half: CurveMetrics
    second_half: CurveMetrics; average_risk_pct: number; open_at_end: number; halted_on: string | null; performance: Performance
    curve: CurvePoint[]; caveats: string[]
  }
}
