import { Fragment, useState } from 'react'
import { useApi } from '../api'
import { Badge, Card, Loading, Table, Title, type Value } from '../components/ui'
import { agentName, dateTime, label } from '../format'
import type { Cycle, ScannerRow } from '../types'

const ORDER = ['screener', 'technical_analyst', 'analyst', 'strategist', 'risk_manager']
const number = (value: unknown, digits = 0) => (typeof value === 'number' ? value.toFixed(digits) : '–')

/** The furthest stage a symbol reached, which is where its story ended. */
const outcome = (row: ScannerRow) => {
  const last = ORDER.filter((a) => row.agents[a]).at(-1)!
  return { agent: last, report: row.agents[last] }
}

/** Reasons that carry a number or a date of their own, so that equal ones can be counted together. */
const SHARED: [RegExp, string][] = [
  [/^IV Rank \d+ is below/, 'Options are not expensive enough (IV Rank too low)'],
  [/^IV Rank is high, but/, 'The symbol already moves more than its options imply'],
  [/^Bearish, but/, 'Bearish, but the market or the symbol is not falling'],
  [/^The method does not use/, 'No clear direction, and the method needs one'],
  [/^Earnings on/, 'Earnings fall inside the planned trade'],
  [/^(Price|Average volume) .* is below/, 'Not traded actively enough'],
  [/^Expected value/, 'Expected value is negative after costs'],
  [/^Credit is only/, 'The credit is too small for the risk'],
  [/^(Not enough liquid|No liquid)/, 'Not enough liquid options'],
  [/one contract risks/, 'One contract is larger than the risk limits allow'],
  [/^(Would push|Stress test)/, 'Too much risk for the whole portfolio'],
]

/** Where symbols stopped, from the most common reason. */
const stops = (rows: ScannerRow[]) => {
  const counts = new Map<string, { agent: string; reason: string; count: number }>()
  for (const row of rows) {
    const { agent, report } = outcome(row)
    if (report.verdict === 'approved') continue
    const reason = SHARED.find(([pattern]) => pattern.test(report.reasons[0]))?.[1] ?? report.reasons[0]
    const key = `${agent} ${reason}`
    counts.set(key, { agent, reason, count: (counts.get(key)?.count ?? 0) + 1 })
  }
  return [...counts.values()].sort((a, b) => b.count - a.count)
}

const HEAD = ['Symbol', 'Group', 'Price', 'IV Rank', 'IV / realised', 'Forecast', 'Outcome', 'Reason']

const cells = (row: ScannerRow): Value[] => {
  const { report } = outcome(row)
  const facts = row.agents.screener.details as Record<string, Value>
  return [row.symbol, row.group && label(row.group), facts.price, facts.iv_rank, facts.iv_hv_ratio, row.agents.analyst?.score,
    label(report.verdict), report.reasons[0]]
}

export const Scanner = () => {
  const { data, error, slow } = useApi<{ cycle: Cycle | null; symbols: ScannerRow[] }>('/scanner')
  const [open, setOpen] = useState<string | null>(null)
  if (!data) return <Loading slow={slow} error={error} />
  if (!data.cycle) return <><Title>Scanner</Title><Card><p className="muted">The market has not been scanned yet.</p></Card></>
  const stopped = stops(data.symbols)
  return (
    <>
      <Title note={`Scan of ${dateTime(data.cycle.started_at)}. Select a symbol to see what each agent said.`}>Scanner</Title>
      <Card title="Why symbols were not traded">
        <p>{data.symbols.filter((r) => outcome(r).report.verdict === 'approved').length} of {data.symbols.length} symbols passed every rule. The others stopped here:</p>
        <Table head={['Reason', 'Agent', 'Symbols']} values={stopped.map((s) => [s.reason, agentName(s.agent), s.count])}>
          {stopped.map((s) => (
            <tr key={s.agent + s.reason}><td className="wide">{s.reason}</td><td>{agentName(s.agent)}</td><td>{s.count}</td></tr>
          ))}
        </Table>
      </Card>
      <Card>
        <Table head={HEAD} values={data.symbols.map(cells)} sortBy={HEAD.indexOf('IV Rank')}>
          {data.symbols.map((row) => {
            const { report } = outcome(row)
            const facts = row.agents.screener.details
            const view = row.agents.analyst
            const good = report.verdict === 'approved'
            return (
              <Fragment key={row.symbol}>
                <tr>
                  <th scope="row">
                    <button className="link" aria-expanded={open === row.symbol} onClick={() => setOpen(open === row.symbol ? null : row.symbol)}>
                      {row.symbol}
                    </button>
                  </th>
                  <td>{row.group && label(row.group)}</td>
                  <td>{number(facts.price, 2)}</td>
                  <td>{number(facts.iv_rank)}</td>
                  <td>{number(facts.iv_hv_ratio, 2)}</td>
                  <td>{view ? <Badge tone={view.verdict === 'bullish' ? 'up' : view.verdict === 'bearish' ? 'down' : ''}>{view.verdict} {number(view.score)}</Badge> : '–'}</td>
                  <td><Badge tone={good ? 'up' : ''}>{label(report.verdict)}</Badge></td>
                  <td className="wide">{report.reasons[0]}</td>
                </tr>
                {open === row.symbol && (
                  <tr className="detail"><td colSpan={8}>
                    {ORDER.filter((a) => row.agents[a]).map((a) => (
                      <div key={a}>
                        <h3>{agentName(a)} <Badge>{label(row.agents[a].verdict)}</Badge></h3>
                        <ul>{row.agents[a].reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                      </div>
                    ))}
                  </td></tr>
                )}
              </Fragment>
            )
          })}
        </Table>
      </Card>
    </>
  )
}
