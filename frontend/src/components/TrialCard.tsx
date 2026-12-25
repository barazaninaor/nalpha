import { useApi } from '../api'
import { label, money, percent, shortDate, signedMoney, titleCase, tone } from '../format'
import type { BotRun, Trial, TrialDay } from '../types'
import { Badge, Card, Loading, Table } from './ui'

const NEEDED = 100

const HEAD = ['Day', 'Status', 'S&P 500', 'VIX', 'Credit', 'Most it can lose', 'Close', 'Result', 'Strikes or reason']

const strikes = (row: TrialDay) => [...row.legs].sort((a, b) => a.strike - b.strike)
  .map((l) => `${l.quantity > 0 ? 'Buy' : 'Sell'} ${l.strike}${l.right}${l.estimated ? '*' : ''}`).join(', ')

/** The live trial has its own record. Nothing here is part of the portfolio. `rows` picks which days to list. */
export const TrialCard = ({ backtest, rows: wanted = 'none' }: { backtest?: BotRun; rows?: 'none' | 'open' | 'all' }) => {
  const { data, error, slow } = useApi<Trial>('/trial')
  if (!data) return <Loading slow={slow} error={error} />
  const expected = backtest?.results
  const rows = data.rows.filter((r) => wanted === 'all' || r.status === 'open')
  const facts = [
    ['Trades', String(data.trades), expected && String(expected.trades)],
    ['Win rate', data.win_rate === null ? '–' : percent(data.win_rate), expected && percent(expected.win_rate)],
    ['Result per trade', data.trades ? signedMoney(data.pnl / data.trades) : '–', expected && signedMoney(expected.average_pnl)],
    ['Average credit', data.average_credit === null ? '–' : money(data.average_credit, 2), expected && money(expected.average_credit, 2)],
  ]
  return (
    <Card title="Live trial: 1:45pm Sandwich, filtered">
      {wanted !== 'all' && <><p>
        One contract a day with virtual money, on real, delayed quotes. It is separate from the portfolio. Result so
        far: <strong className={tone(data.pnl)}>{signedMoney(data.pnl)}</strong>.
      </p>
      <Table head={['Measure', 'Live', 'Backtest']} values={facts.map((f) => f)}>
        {facts.map(([name, live, past]) => <tr key={name}><th scope="row">{titleCase(name!)}</th><td>{live}</td><td>{past ?? '–'}</td></tr>)}
      </Table>
      <p className="muted">
        {data.trades} of {NEEDED} trades needed before a verdict. The backtest credit is before slippage and its prices are modelled, which probably flatters it.
        Quotes are about 15 minutes old, so the trial looks between 2:00pm and 2:30pm New York time.
      </p></>}
      {wanted !== 'none' && <>{rows.length ? (
        <Table head={HEAD} sortBy={0} values={rows.map((r) => [r.day, r.status, r.spot, r.vix, r.credit, r.risk, r.close, r.pnl, r.reason ?? strikes(r)])}>
          {rows.map((r) => (
            <tr key={r.day}>
              <th scope="row">{shortDate(r.day)}</th>
              <td><Badge>{label(r.status)}</Badge></td>
              <td>{r.spot.toFixed(0)}</td>
              <td>{r.vix.toFixed(1)}</td>
              <td>{money(r.credit, 2)}</td>
              <td>{r.risk === null ? '–' : money(r.risk)}</td>
              <td>{r.close === null ? '–' : r.close.toFixed(0)}</td>
              <td className={tone(r.pnl ?? 0)}>{r.pnl === null ? '–' : signedMoney(r.pnl)}</td>
              <td className="wide">{r.reason ?? strikes(r)}</td>
            </tr>
          ))}
        </Table>
      ) : <p className="muted">{wanted === 'open' ? 'No open trade now.' : 'No day has been decided yet.'}</p>}
        <p className="muted">* The free feed leaves out this strike, so its price is estimated from the strikes on both sides.</p></>}
    </Card>
  )
}
