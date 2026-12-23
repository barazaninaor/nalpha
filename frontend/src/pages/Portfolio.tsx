import { useApi } from '../api'
import { PerformanceTables } from '../components/PerformanceTables'
import { Badge, Card, Loading, Table, Title } from '../components/ui'
import { label, money, percent, shortDate, signedMoney, tone } from '../format'
import type { Leg, Performance, Position } from '../types'

const legs = (items: Leg[]) =>
  items.map((l) => `${l.quantity > 0 ? '+' : '−'}${Math.abs(l.quantity)} ${l.strike}${l.right}`).join('  ')

// Long or short describes the premium, not the market view: a long put spread is bearish.
const Side = ({ side }: { side: Position['side'] }) => (
  <Badge tone={side === 'short' ? 'up' : 'accent'}>{side === 'short' ? 'Short premium' : 'Long premium'}</Badge>
)

export const Portfolio = () => {
  const { data, error, slow } = useApi<{ open: Position[]; closed: Position[]; performance: Performance }>('/positions')
  if (!data) return <Loading slow={slow} error={error} />
  return (
    <>
      <Title>Portfolio</Title>
      <Card title={`Open positions (${data.open.length})`}>
        {data.open.length ? (
          <Table head={['Symbol', 'Side', 'Strategy', 'Legs', 'Contracts', 'Expires', 'Days left', 'Chance of profit', 'Max profit', 'Max loss', 'Take profit at', 'Stop loss at', 'Result now']}
            values={data.open.map((p) => [p.symbol, p.side, label(p.strategy), legs(p.legs), p.contracts, p.expiration, p.days_left, p.pop,
              p.max_profit, p.risk, p.take_profit, p.stop_loss === null ? null : -p.stop_loss, p.pnl])}>
            {data.open.map((p) => (
              <tr key={p.id}>
                <th scope="row">{p.symbol}</th>
                <td><Side side={p.side} /></td>
                <td>{label(p.strategy)} {p.rolls > 0 && <Badge>rolled</Badge>}</td>
                <td className="mono">{legs(p.legs)}</td>
                <td>{p.contracts}</td>
                <td>{shortDate(p.expiration)}</td>
                <td>{p.days_left}</td>
                <td>{percent(p.pop * 100, 0)}</td>
                <td>{money(p.max_profit)}</td>
                <td>{money(p.risk)}</td>
                <td className="up">{signedMoney(p.take_profit)}</td>
                <td className="down">{p.stop_loss === null ? 'None' : signedMoney(-p.stop_loss)}</td>
                <td className={tone(p.pnl)}>{signedMoney(p.pnl)}</td>
              </tr>
            ))}
          </Table>
        ) : <p className="muted">No open positions. The system holds cash when no trade meets every rule.</p>}
      </Card>
      <PerformanceTables data={data.performance} />
      <Card title={`Closed trades (${data.closed.length})`}>
        {data.closed.length ? (
          <Table head={['Symbol', 'Side', 'Strategy', 'Opened', 'Closed', 'Reason', 'Result']}
            values={data.closed.map((p) => [p.symbol, p.side, label(p.strategy), p.opened_on, p.closed_on, p.exit_reason, p.pnl])}>
            {data.closed.map((p) => (
              <tr key={p.id}>
                <th scope="row">{p.symbol}</th>
                <td><Side side={p.side} /></td>
                <td>{label(p.strategy)}</td>
                <td>{shortDate(p.opened_on)}</td>
                <td>{p.closed_on && shortDate(p.closed_on)}</td>
                <td className="wide">{p.exit_reason}</td>
                <td className={tone(p.pnl)}>{signedMoney(p.pnl)}</td>
              </tr>
            ))}
          </Table>
        ) : <p className="muted">No trade has been closed yet.</p>}
      </Card>
    </>
  )
}
