import { useState } from 'react'
import { useApi } from '../api'
import { Badge, Card, Loading, Table, Title } from '../components/ui'
import { agentName, dateTime, label } from '../format'
import type { Cycle, Report } from '../types'

export const Agents = () => {
  const { data: cycles, error, slow } = useApi<Cycle[]>('/cycles')
  const [chosen, setChosen] = useState<number | null>(null)
  const [agent, setAgent] = useState('all')
  const id = chosen ?? cycles?.[0]?.id ?? null
  const { data: detail, error: detailError } = useApi<{ cycle: Cycle; reports: Report[] }>(id === null ? null : `/cycles/${id}`)
  if (!cycles) return <Loading slow={slow} error={error} />
  if (!cycles.length) return <><Title>Agents</Title><Card><p className="muted">No runs yet.</p></Card></>
  const names = [...new Set(detail?.reports.map((r) => r.agent))]
  const shown = detail?.reports.filter((r) => agent === 'all' || r.agent === agent) ?? []
  return (
    <>
      <Title note="Every decision, and the reasons given for it at the time.">Agents</Title>
      <div className="filters">
        <label>Run
          <select value={id ?? ''} onChange={(e) => setChosen(Number(e.target.value))}>
            {cycles.map((c) => <option key={c.id} value={c.id}>{dateTime(c.started_at)} ({c.status})</option>)}
          </select>
        </label>
        <label>Agent
          <select value={agent} onChange={(e) => setAgent(e.target.value)}>
            <option value="all">All agents</option>
            {names.map((n) => <option key={n} value={n}>{agentName(n)}</option>)}
          </select>
        </label>
      </div>
      {!detail ? <Loading error={detailError} /> : (
        <Card>
          {detail.cycle.error && <p className="down">This run failed: {detail.cycle.error}</p>}
          {detail.cycle.summary.method && <p className="muted">Method version {detail.cycle.summary.method}. It changes whenever a trading rule changes.</p>}
          <Table head={['Agent', 'Symbol', 'Verdict', 'Score', 'Reasons']}
            values={shown.map((r) => [agentName(r.agent), r.symbol, label(r.verdict), r.score, r.reasons.join('. ')])}>
            {shown.map((r) => (
              <tr key={r.id}>
                <td>{agentName(r.agent)}</td>
                <th scope="row">{r.symbol ?? '–'}</th>
                <td><Badge>{label(r.verdict)}</Badge></td>
                <td>{r.score ?? '–'}</td>
                <td className="wide">{r.reasons.join('. ')}</td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </>
  )
}
