import { useState } from 'react'
import { useApi } from '../api'
import { EquityChart } from '../components/EquityChart'
import { GoalCard } from '../components/GoalCard'
import { PerformanceTables } from '../components/PerformanceTables'
import { RiskReportCards } from '../components/RiskReportCards'
import { ValidationCard, Verdict } from '../components/Verdict'
import { Card, Loading, Table, Title } from '../components/ui'
import { percent, shortDate, signedPercent, tone, verdictRank, titleCase } from '../format'
import type { BacktestRun } from '../types'

export const Backtest = () => {
  const { data, error, slow } = useApi<BacktestRun[]>('/backtests')
  const [chosen, setChosen] = useState<number | null>(null)
  if (!data) return <Loading slow={slow} error={error} />
  if (!data.length) return <><Title>Backtest</Title><Card><p className="muted">No backtest has been stored yet.</p></Card></>
  const run = data.find((r) => r.id === chosen) ?? data[0]
  const { results } = run
  return (
    <>
      <Title note={`${shortDate(results.start)} to ${shortDate(results.end)}. The same agents that trade daily, replayed over history.`}>Backtest</Title>
      <Card title="Read this first" className="notice">
        <ul>{results.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
      </Card>
      <Card title="Experiments">
        <Table head={['Experiment', 'Verdict', 'Trades', 'Win rate', 'Return', 'Per year', 'Worst drawdown', 'Volatility', 'Falling months', 'Sharpe', 'Profit factor', 'First half', 'Second half']}
          values={[...data.map(({ name, results: r }) => {
            const all = r.performance.overall
            return [name, verdictRank(r.validation), all?.trades ?? 0, all?.win_rate, r.metrics.total_return_pct, r.metrics.cagr_pct,
              r.metrics.max_drawdown_pct, r.metrics.volatility_pct, r.falling_months?.average_pct, r.metrics.sharpe, all?.profit_factor, r.first_half.total_return_pct, r.second_half.total_return_pct]
          }), ['Holding SPY', null, null, null, results.benchmark.total_return_pct, results.benchmark.cagr_pct,
            results.benchmark.max_drawdown_pct, results.benchmark.volatility_pct, results.falling_months?.market_pct, results.benchmark.sharpe]]}>
          {data.map((r) => {
            const m = r.results.metrics
            const all = r.results.performance.overall
            return (
              <tr key={r.id} className={r.id === run.id ? 'selected' : ''}>
                <th scope="row"><button className="link" onClick={() => setChosen(r.id)}>{titleCase(r.name)}</button></th>
                <td><Verdict data={r.results.validation} /></td>
                <td>{all?.trades ?? 0}</td>
                <td>{all ? percent(all.win_rate) : '–'}</td>
                <td className={tone(m.total_return_pct)}>{signedPercent(m.total_return_pct)}</td>
                <td>{signedPercent(m.cagr_pct)}</td>
                <td>{percent(m.max_drawdown_pct)}</td>
                <td>{percent(m.volatility_pct)}</td>
                <td className={tone(r.results.falling_months?.average_pct ?? 0)}>{r.results.falling_months ? signedPercent(r.results.falling_months.average_pct, 2) : '–'}</td>
                <td>{m.sharpe}</td>
                <td>{all?.profit_factor ?? '–'}</td>
                <td>{signedPercent(r.results.first_half.total_return_pct)}</td>
                <td>{signedPercent(r.results.second_half.total_return_pct)}</td>
              </tr>
            )
          })}
          <tr>
            <th scope="row">Holding SPY</th><td>–</td><td>–</td><td>–</td>
            <td className={tone(results.benchmark.total_return_pct)}>{signedPercent(results.benchmark.total_return_pct)}</td>
            <td>{signedPercent(results.benchmark.cagr_pct)}</td><td>{percent(results.benchmark.max_drawdown_pct)}</td>
            <td>{percent(results.benchmark.volatility_pct)}</td><td className="down">{results.falling_months ? signedPercent(results.falling_months.market_pct, 2) : '–'}</td>
            <td>{results.benchmark.sharpe}</td><td>–</td><td>–</td><td>–</td>
          </tr>
        </Table>
        <p className="muted">Volatility is the yearly standard deviation. Falling months is the average result in months when SPY fell.</p>
      </Card>
      <Card title={run.name}>
        {results.halted_on && <p className="muted">Stopped opening trades on {shortDate(results.halted_on)}, when the 15% drawdown limit was reached.</p>}
        <EquityChart data={results.curve} />
      </Card>
      <GoalCard results={results} />
      <ValidationCard data={results.validation} />
      {results.risk_report && <RiskReportCards data={results.risk_report} deepest={results.metrics.max_drawdown_pct} />}
      <PerformanceTables data={results.performance} />
    </>
  )
}
