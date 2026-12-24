import { label, money, percent, signedMoney, tone, titleCase } from '../format'
import type { Performance, Summary } from '../types'
import { Card, Table } from './ui'

const Rows = ({ rows, pinned }: { rows: Record<string, Summary>; pinned?: number }) => (
  <Table pinned={pinned} head={['Name', 'Trades', 'Win rate', 'Predicted', 'Average win', 'Average loss', 'Profit factor', 'Days', 'Result']}
    values={Object.entries(rows).map(([name, s]) => [label(name), s.trades, s.win_rate, s.predicted_pop, s.average_win, s.average_loss,
      s.profit_factor, s.average_days, s.pnl])}>
    {Object.entries(rows).map(([name, s]) => (
      <tr key={name}>
        <th scope="row">{titleCase(label(name))}</th>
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
      <Card title="Results by strategy"><Rows pinned={1} rows={{ all_trades: data.overall, ...data.by_strategy }} /></Card>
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
