import { Link } from 'react-router-dom'
import { dateTime, money, percent, shortDate, signedMoney, signedPercent, titleCase, tone } from '../format'
import { strategyName } from '../owner'
import type { OwnPortfolio, OwnPosition } from '../types'
import { Card, Stat } from './ui'

export const Source = ({ data }: { data: OwnPortfolio }) => (
  <>{data.at ? <>From IBKR{data.account?.paper ? ', demo account' : ''}, {dateTime(data.at)}. </> : null}
    {data.connected ? 'TWS is connected.' : 'TWS is not connected. Open TWS and run nalpha-live.bat to update.'}</>
)

const position = (p: OwnPosition) => `${p.symbol} ${strategyName(p.strategy)}${p.expiration ? `, ${shortDate(p.expiration)}` : ''}`

/** What the owner should look at today. */
export const Attention = ({ data }: { data: OwnPortfolio }) => {
  const { risk } = data
  const whole = !risk ? [] : [
    ...(risk.risk_pct > risk.limits.all ? [`Your open trades can lose ${percent(risk.risk_pct)} of the portfolio. The limit is ${risk.limits.all}%.`] : []),
    ...(risk.cash_pct < risk.limits.cash ? [`Cash is ${percent(risk.cash_pct)} of the portfolio. The course keeps at least ${risk.limits.cash}%.`] : []),
    // One trade that is too large is already listed by itself.
    ...risk.by_symbol.filter((s) => s.pct > risk.limits.one && data.positions.filter((p) => p.symbol === s.symbol && p.expiration).length > 1)
      .map((s) => `All trades in ${s.symbol} together can lose ${percent(s.pct)} of the portfolio.`),
  ]
  const found = data.positions.filter((p) => p.alerts.length)
  if (!data.account) return null
  return (
    <Card title="Needs your attention">
      {!whole.length && !found.length ? <p>Nothing now. {data.positions.length ? 'No open trade reached a target, a limit or its last week.' : 'You have no open positions.'}</p> : (
        <ul className="review">
          {whole.map((text) => <li key={text}><b className="down">Risk</b><span>{text}</span></li>)}
          {found.flatMap((p) => p.alerts.map((a) => (
            <li key={`${p.symbol}${p.expiration}${a.text}`}><b className={a.kind === 'risk' ? 'down' : a.kind === 'profit' ? 'up' : 'accent'}>{titleCase(a.kind)}</b>
              <span><strong>{position(p)}:</strong> {a.text}</span></li>
          )))}
        </ul>
      )}
    </Card>
  )
}

export const OwnerStats = ({ data }: { data: OwnPortfolio }) => {
  const { account, risk, returns } = data
  if (!account) return <Card className="notice"><p>Your account has not been read yet. Open TWS on your computer and run nalpha-live.bat. Trades that you add on the <Link to="/transactions">Transactions</Link> page are kept also without it.</p></Card>
  const period = (name: string) => returns.periods.find((p) => p.name === name)
  const [today, all] = [period('Today'), period('Since the start')]
  const open = data.positions.reduce((sum, p) => sum + p.pnl, 0)
  const spy = returns.curve.at(-1)?.spy
  return (
    <div className="grid stats owner">
      <Stat name="Portfolio value" value={money(account.size)} note={`${money(account.cash)} in cash, ${money(account.free)} free for new trades`} />
      <Stat name="Today" value={today?.full ? signedMoney(today.pnl) : '–'} tone={today?.full ? tone(today.pnl) : ''} note={today?.full ? signedPercent(today.pct, 2) : 'Known from the second day of the record'} />
      <Stat name="Return since the start" value={all ? signedPercent(all.pct, 2) : '–'} tone={tone(all?.pct ?? 0)}
        note={returns.since ? `Since ${shortDate(returns.since)}${spy == null ? '' : `. S&P 500: ${signedPercent(spy, 2)}`}` : undefined} />
      <Stat name="Open result" value={signedMoney(open)} tone={tone(open)} note={`${data.positions.length} open position${data.positions.length === 1 ? '' : 's'}`} />
      <Stat name="At risk" value={money(account.at_risk)} note={risk ? `${percent(risk.risk_pct)} of the portfolio. The limit is ${risk.limits.all}%.` : undefined} />
      <Stat name="Earned per day from time" value={signedMoney(risk?.theta ?? 0)} tone={tone(risk?.theta ?? 0)} note="Theta of all positions" />
    </div>
  )
}
