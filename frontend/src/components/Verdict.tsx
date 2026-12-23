import type { Validation } from '../types'
import { label } from '../format'
import { Badge, Card } from './ui'

const TONE = { supported: 'up', unproven: 'accent', rejected: 'down' }

export const Verdict = ({ data }: { data: Validation }) => <Badge tone={TONE[data.verdict]}>{label(data.verdict)}</Badge>

export const ValidationCard = ({ data }: { data: Validation }) => (
  <Card title={<>Strategy Validator <Verdict data={data} /></>}>
    <ul className="checks">
      {data.checks.map((c) => (
        <li key={c.name}>
          <span className={c.passed ? 'up' : 'down'}>{c.passed ? 'Pass' : 'Fail'}</span> {c.name} <span className="muted">{c.note}</span>
        </li>
      ))}
    </ul>
  </Card>
)
