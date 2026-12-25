import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api'
import { Card, Loading, Table, Title } from '../components/ui'
import { TrialCard } from '../components/TrialCard'
import { ValidationCard, Verdict } from '../components/Verdict'
import { money, percent, shortDate, signedMoney, tone, verdictRank, titleCase } from '../format'
import type { BotRun } from '../types'

export const Bots = () => {
  const { data, error, slow } = useApi<BotRun[]>('/bots')
  const [chosen, setChosen] = useState<number | null>(null)
  if (!data) return <Loading slow={slow} error={error} />
  if (!data.length) return <><Title>Bots</Title><Card><p className="muted">No bot has been tested yet.</p></Card></>
  const run = data.find((b) => b.id === chosen) ?? data[0]
  return (
    <>
      <Title note={`Option Alpha's public example bots, tested on the S&P 500 from ${shortDate(run.results.start)} to ${shortDate(run.results.end)}`}>Bots</Title>
      <TrialCard backtest={data.find((b) => b.name === '1:45pm Sandwich, filtered')} />
      <p>Every bot has its own <Link to="/bots/portfolio">portfolio</Link> and <Link to="/bots/transactions">transactions</Link>.</p>
      <Card title="Read this first" className="notice">
        <ul>
          <li>Index prices and one-day volatility (VIX1D) are real. Option prices are modelled, and same-day options are sensitive to that.</li>
          <li>One contract per trade. Costs assume $0.05 slippage and $1.30 in fees per leg.</li>
          <li>Overnight Gamma Scalper could not be tested. It needs historical open interest, which is not free.</li>
          <li>Nalpha tries only the filtered Sandwich, with virtual money and a separate record. The others are here for research.</li>
        </ul>
      </Card>
      <Card title="Results">
        <Table head={['Bot', 'Verdict', 'Plan', 'Trades', 'Win rate', 'Result', 'Per trade', 'Average risk', 'Profit factor', 'Worst drawdown']}
          values={data.map(({ name, results: r }) => [name, verdictRank(r.validation), r.plan, r.trades, r.win_rate, r.pnl, r.average_pnl,
            r.average_risk, r.profit_factor, r.max_drawdown])}>
          {data.map(({ id, name, results: r }) => (
            <tr key={id} className={id === run.id ? 'selected' : ''}>
              <th scope="row"><button className="link" onClick={() => setChosen(id)}>{titleCase(name)}</button></th>
              <td><Verdict data={r.validation} /></td>
              <td className="wide">{r.plan}</td>
              <td>{r.trades}</td>
              <td>{percent(r.win_rate)}</td>
              <td className={tone(r.pnl)}>{signedMoney(r.pnl)}</td>
              <td className={tone(r.average_pnl)}>{signedMoney(r.average_pnl)}</td>
              <td>{money(r.average_risk)}</td>
              <td>{r.profit_factor ?? '–'}</td>
              <td>{money(r.max_drawdown)}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={`${run.name}: running result, one contract`}>
        <div className="chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={run.results.curve} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#30363d" vertical={false} />
              <XAxis dataKey="day" tickFormatter={shortDate} minTickGap={60} stroke="#b1bac4" fontSize={12} tickLine={false} />
              <YAxis tickFormatter={(v: number) => money(v)} stroke="#b1bac4" fontSize={12} width={76} tickLine={false} axisLine={false} />
              <Tooltip labelFormatter={(day) => shortDate(String(day))} formatter={(value) => signedMoney(Number(value))}
                contentStyle={{ background: '#161b22', border: '1px solid #30363d', borderRadius: 8 }} />
              <Line name="Result" dataKey="pnl" stroke="#58a6ff" strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <ValidationCard data={run.results.validation} />
    </>
  )
}
