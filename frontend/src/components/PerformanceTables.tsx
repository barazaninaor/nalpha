import { label, money, percent, signedMoney, tone } from '../format'
import type { Performance, Summary } from '../types'
import { Card, Table } from './ui'

const Rows = ({ rows }: { rows: Record<string, Summary> }) => (
  <Table head={['', 'Trades', 'Win rate', 'Predicted', 'Average win', 'Average loss', 'Profit factor', 'Days', 'Result']}>
    {Object.entries(rows).map(([name, s]) => (
      <tr key={name}>
        <th scope="row">{label(name)}</th>
        <td>{s.trades}</td>
        <td>{percent(s.win_rate)}</td>
        <td>{percent(s.predicted_pop)}</td>
        <td>{money(s.average_win)}</td>
        <td>{money(s.average_loss)}</td>
        <td>{s.profit_factor ?? '–'}</td>
        <td>{s.average_days}</td>
        <td className={tone(s.pnl)}>{signedMoney(s.pnl)}</td>
      </tr>
    ))}
  </Table>
)

export const PerformanceTables = ({ data }: { data: Performance }) =>
  data.overall && (
    <>
      <Card title="Results by strategy"><Rows rows={{ all_trades: data.overall, ...data.by_strategy }} /></Card>
      <Card title="Results by forecast">
        <Rows rows={data.by_direction} />
        {data.forecast && (
          <p className="muted">
            The price moved in the forecast direction in {percent(data.forecast.correct_pct)} of {data.forecast.calls} directional
            trades. 50% is a coin flip.
          </p>
        )}
      </Card>
      {data.by_regime && <Card title="Results by market regime when opened"><Rows rows={data.by_regime} /></Card>}
      <Card title="Results by market group"><Rows rows={data.by_group} /></Card>
    </>
  )
