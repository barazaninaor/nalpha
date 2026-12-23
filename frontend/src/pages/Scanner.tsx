import { Fragment, useState } from 'react'
import { useApi } from '../api'
import { Badge, Card, Loading, Table, Title } from '../components/ui'
import { agentName, dateTime, label } from '../format'
import type { Cycle, ScannerRow } from '../types'

const ORDER = ['screener', 'technical_analyst', 'analyst', 'strategist', 'risk_manager']
const number = (value: unknown, digits = 0) => (typeof value === 'number' ? value.toFixed(digits) : '–')

/** The furthest stage a symbol reached, which is where its story ended. */
const outcome = (row: ScannerRow) => {
  const last = ORDER.filter((a) => row.agents[a]).at(-1)!
  return { agent: last, report: row.agents[last] }
}

export const Scanner = () => {
  const { data, error, slow } = useApi<{ cycle: Cycle | null; symbols: ScannerRow[] }>('/scanner')
  const [open, setOpen] = useState<string | null>(null)
  if (!data) return <Loading slow={slow} error={error} />
  if (!data.cycle) return <><Title>Scanner</Title><Card><p className="muted">The market has not been scanned yet.</p></Card></>
  const rows = [...data.symbols].sort((a, b) =>
    Object.keys(b.agents).length - Object.keys(a.agents).length
    || (b.agents.screener.score ?? -1) - (a.agents.screener.score ?? -1))
  return (
    <>
      <Title note={`Scan of ${dateTime(data.cycle.started_at)}. Select a symbol to see what each agent said.`}>Scanner</Title>
      <Card>
        <Table head={['Symbol', 'Group', 'Price', 'IV rank', 'IV / realised', 'Forecast', 'Outcome', 'Reason']}>
          {rows.map((row) => {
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
