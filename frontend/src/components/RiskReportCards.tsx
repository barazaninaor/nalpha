import { percent, shortDate, signedMoney, signedPercent, tone } from '../format'
import type { RiskReport, Spell } from '../types'
import { Card, Table } from './ui'

const spell = (s: Spell) =>
  `${percent(s.depth_pct)} deep, ${s.days} days, from ${shortDate(s.start)} ${s.recovered ? 'until it recovered on' : 'and not recovered by'} ${shortDate(s.end)}`

/** What following the method would have felt like, and what a less lucky order of days could do. */
export const RiskReportCards = ({ data, deepest }: { data: RiskReport; deepest: number }) => {
  const { worst, under_water: water, reordered, parts } = data
  const periods = Object.entries(worst) as [string, typeof worst.day][]
  return (
    <>
      <Card title="Hardest periods">
        <Table head={['Period', 'Ended', 'Nalpha', 'SPY']} values={periods.map(([name, p]) => [name, p.end, p.nalpha_pct, p.spy_pct])}>
          {periods.map(([name, p]) => (
            <tr key={name}>
              <th scope="row">Worst {name === 'day' ? 'Day' : name === 'week' ? 'Week' : 'Month'}</th>
              <td>{shortDate(p.end)}</td>
              <td className={tone(p.nalpha_pct)}>{signedPercent(p.nalpha_pct, 2)}</td>
              <td className={tone(p.spy_pct)}>{signedPercent(p.spy_pct, 2)}</td>
            </tr>
          ))}
        </Table>
        {water.deepest && <p>Deepest fall: {spell(water.deepest)}.</p>}
        {water.longest && <p>Longest wait for a new high: {spell(water.longest)}.</p>}
        <p>
          The worst drawdown was {percent(deepest)}. With the same days in another order it was {percent(reordered.typical_pct)} in
          a typical case and {percent(reordered.bad_pct)} in a bad one (1 in 20). This is not a limit on future losses.
        </p>
        <p className="muted">Based on {reordered.simulations} random orders, in blocks of five days.</p>
      </Card>
      <Card title="Options and base">
        <Table head={['Part', 'Profit', 'Volatility']} values={(['options', 'base'] as const).map((k) => [k, parts.profit[k], parts.volatility_pct[k]])}>
          {(['options', 'base'] as const).map((k) => (
            <tr key={k}>
              <th scope="row">{k === 'options' ? 'Options' : 'Base'}</th>
              <td className={tone(parts.profit[k])}>{signedMoney(parts.profit[k])}</td>
              <td>{percent(parts.volatility_pct[k])}</td>
            </tr>
          ))}
        </Table>
        {parts.correlation !== null && (
          <p>
            Correlation {parts.correlation.toFixed(2)}, where 0 means unrelated and 1 means they move together. Both lost money
            on {percent(parts.both_lost_pct)} of days.
          </p>
        )}
      </Card>
      <Card title="Results by year">
        <Table head={['Year', 'Nalpha', 'SPY', 'Trades opened']} values={data.years.map((y) => [y.year, y.nalpha_pct, y.spy_pct, y.trades])}>
          {data.years.map((y) => (
            <tr key={y.year}>
              <th scope="row">{y.year}</th>
              <td className={tone(y.nalpha_pct)}>{signedPercent(y.nalpha_pct)}</td>
              <td className={tone(y.spy_pct)}>{signedPercent(y.spy_pct)}</td>
              <td>{y.trades}</td>
            </tr>
          ))}
        </Table>
        <p className="muted">Trades were opened on {percent(data.days_with_entries_pct)} of trading days. Staying out is part of the method.</p>
      </Card>
    </>
  )
}
