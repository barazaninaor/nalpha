import { percent, signedPercent } from '../format'
import type { BacktestRun, CurvePoint } from '../types'
import { Badge, Card } from './ui'

const YEARLY_RETURN = 10

/** The curve holds the total return in percent, so each month compares its last point with the month before. */
const monthlyReturns = (curve: CurvePoint[]) => {
  const lastOfMonth = new Map(curve.map((p) => [p.day.slice(0, 7), 1 + p.nalpha / 100]))
  const values = [1, ...lastOfMonth.values()]
  return values.slice(1).map((v, i) => (v / values[i] - 1) * 100)
}

/** The owner's goal: money to live on. High returns are welcome, but only if they are steady in every market. */
export const GoalCard = ({ results }: { results: BacktestRun['results'] }) => {
  const { metrics, benchmark, falling_months: falling } = results
  const months = monthlyReturns(results.curve)
  const positive = 100 * months.filter((m) => m > 0).length / months.length
  const checks = [
    { name: 'Earns 10% or more a year', passed: metrics.cagr_pct >= YEARLY_RETURN,
      note: `${signedPercent(metrics.cagr_pct)} a year, without interest on idle cash` },
    { name: 'At most half of the volatility of SPY', passed: metrics.volatility_pct <= benchmark.volatility_pct / 2,
      note: `${percent(metrics.volatility_pct)} against ${percent(benchmark.volatility_pct)}` },
    ...(falling ? [{ name: 'Does not lose in falling months', passed: falling.average_pct >= 0,
      note: `${signedPercent(falling.average_pct, 2)} on average, against ${signedPercent(falling.market_pct, 2)} for SPY` }] : []),
    { name: 'Profitable in at least 70% of months', passed: positive >= 70,
      note: `${percent(positive)} of months, the worst one ${signedPercent(Math.min(...months))}` },
  ]
  const met = checks.every((c) => c.passed)
  return (
    <Card title={<>Goal: Steady Income <Badge tone={met ? 'up' : 'down'}>{met ? 'Met' : 'Not met'}</Badge></>}>
      <ul className="checks">
        {checks.map((c) => (
          <li key={c.name}>
            <span className={c.passed ? 'up' : 'down'}>{c.passed ? 'Pass' : 'Fail'}</span> {c.name} <span className="muted">{c.note}</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}
