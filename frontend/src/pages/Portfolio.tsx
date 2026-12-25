import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EquityChart } from '../components/EquityChart'
import { OrderList, Ticket } from '../components/Orders'
import { Attention, OwnerStats, Source } from '../components/Owner'
import { Card, Loading, Meter, Table, Title } from '../components/ui'
import { label, money, percent, shortDate, signedMoney, signedPercent, titleCase, tone } from '../format'
import { useIbkr, useIbkrQuotes } from '../ibkr'
import { legText, strategyName, useOwner } from '../owner'
import type { Right } from '../trade'
import type { OwnPortfolio, OwnPosition, OwnSummary } from '../types'

const dollars = (value: number | null, none = 'No Limit') => (value === null ? none : money(value))
const keyOf = (p: OwnPosition) => p.symbol + p.expiration

const Positions = ({ data }: { data: OwnPortfolio }) => {
  const [chosen, setChosen] = useState('')
  const open = data.positions.find((p) => keyOf(p) === chosen)
  if (!data.positions.length) return <Card title="Open positions"><p>No open positions{data.at ? '' : ' are known yet'}.</p></Card>
  const share = (p: OwnPosition) => (p.max_profit ? (100 * p.pnl) / p.max_profit : null)
  return (
    <Card title={`Open positions (${data.positions.length})`}>
      <Table head={['Symbol', 'Strategy', 'Legs', 'Expires', 'Days left', 'Stock price', 'Break-even', 'Result now', 'Of max profit', 'Max profit', 'Max loss', 'Chance of profit', 'Delta', 'Theta', 'Vega']}
        values={data.positions.map((p) => [p.symbol, p.strategy, p.legs.map(legText).join(' '), p.expiration, p.days, p.spot, p.break_evens[0], p.pnl, share(p), p.max_profit, p.max_loss, p.chance, p.greeks?.delta, p.greeks?.theta, p.greeks?.vega])}>
        {data.positions.map((p) => (
          <tr key={keyOf(p)} className={p === open ? 'selected' : ''}>
            <th scope="row"><button className="link" onClick={() => setChosen(p === open ? '' : keyOf(p))}>{p.symbol}</button></th>
            <td>{strategyName(p.strategy)}</td><td className="mono">{p.legs.map(legText).join('  ')}</td>
            <td>{p.expiration ? shortDate(p.expiration) : '–'}</td><td>{p.days ?? '–'}</td><td>{p.spot?.toFixed(2) ?? '–'}</td>
            <td>{p.break_evens.map((b) => b.toFixed(2)).join(' / ') || '–'}</td><td className={tone(p.pnl)}>{signedMoney(p.pnl)}</td>
            <td>{share(p) === null ? '–' : percent(share(p)!, 0)}</td><td>{dollars(p.max_profit)}</td><td>{p.covered ? 'Covered' : dollars(p.max_loss)}</td>
            <td>{p.chance === null ? '–' : `${p.chance}%`}</td><td>{p.greeks?.delta.toFixed(1) ?? '–'}</td><td>{p.greeks ? signedMoney(p.greeks.theta) : '–'}</td><td>{p.greeks ? signedMoney(p.greeks.vega) : '–'}</td>
          </tr>
        ))}
      </Table>
      {open ? (
        <>
          <h3>{open.symbol} {strategyName(open.strategy)}</h3>
          <Table head={['Leg', 'Price', 'Value', 'Result', 'IV', 'Delta', 'Gamma', 'Theta', 'Vega']} values={open.legs.map((l) => [l.strike, l.price, l.value, l.pnl, l.iv, l.delta, l.gamma, l.theta, l.vega])}>
            {open.legs.map((l) => (
              <tr key={l.right + l.strike}><th scope="row">{legText(l)}</th><td>{l.price?.toFixed(2) ?? '–'}</td><td>{money(l.value)}</td><td className={tone(l.pnl)}>{signedMoney(l.pnl)}</td>
                <td>{l.iv ? percent(l.iv * 100) : '–'}</td><td>{l.delta?.toFixed(3) ?? '–'}</td><td>{l.gamma?.toFixed(4) ?? '–'}</td><td>{l.theta?.toFixed(3) ?? '–'}</td><td>{l.vega?.toFixed(3) ?? '–'}</td></tr>
            ))}
          </Table>
          <p>{open.opened_for >= 0 ? 'Received' : 'Paid'} {money(Math.abs(open.opened_for))} when opened, fees included. <Link to={`/calculator?symbol=${open.symbol}`}>Open {open.symbol} in the Calculator</Link></p>
          {closable(open) ? <div className="calc"><h3>Close This Position</h3><ClosePosition position={open} /></div> : <p>{open.expiration ? 'These legs have different sizes. Close them in TWS.' : 'Shares are closed in TWS.'}</p>}
        </>
      ) : <p className="muted">Choose a symbol to see each leg or to close the position. Prices and results are from IBKR. The chance and the Greeks are calculated here, and are for the whole position.</p>}
    </Card>
  )
}

/** Closes a whole position, or some of its contracts, with one order. */
const ClosePosition = ({ position: p }: { position: OwnPosition }) => {
  const { data: state } = useIbkr()
  const legs = p.legs.map((l) => ({ right: l.right as Right, side: (l.quantity > 0 ? -1 : 1) as 1 | -1, strike: l.strike }))
  const { quotes } = useIbkrQuotes(Boolean(state?.connected), p.symbol, p.expiration ?? '', legs.map((l) => l.right + l.strike).sort().join(','))
  const live = legs.map((l) => quotes?.legs[l.right + l.strike])
  // What the contracts are worth now, for one share of one unit.
  const worth = p.legs.reduce((sum, l) => sum + Math.sign(l.quantity) * (l.price ?? 0), 0)
  return <Ticket key={keyOf(p)} symbol={p.symbol} strategy={p.strategy} expiration={p.expiration!} legs={legs} closing net={worth} contracts={p.contracts} most={p.contracts} state={state}
    quotes={live.map((q) => (q?.bid && q.ask ? { bid: q.bid, ask: q.ask } : undefined))} />
}
const closable = (p: OwnPosition) => p.expiration !== null && p.legs.length <= 4 && p.legs.every((l) => l.right && Math.abs(l.quantity) === p.contracts)

const Returns = ({ data: { returns } }: { data: OwnPortfolio }) => (
  <Card title="Returns">
    {returns.curve.length > 1 ? <EquityChart data={returns.curve} name="Your portfolio" /> : <p>The chart starts on the second day of the record.</p>}
    {returns.periods.length > 0 && (
      <Table head={['Period', 'Result', 'Return']} values={returns.periods.map((p) => [p.name, p.pnl, p.pct])}>
        {returns.periods.map((p) => <tr key={p.name}><th scope="row">{titleCase(p.name)}{p.full ? '' : ' *'}</th><td className={tone(p.pnl)}>{signedMoney(p.pnl)}</td><td className={tone(p.pct)}>{signedPercent(p.pct, 2)}</td></tr>)}
      </Table>
    )}
    <p className="muted">
      {returns.periods.some((p) => !p.full) && returns.since && `* The record starts on ${shortDate(returns.since)}, inside this period. `}
      Now {percent(returns.drawdown_pct, 2)} below the peak. The deepest fall was {percent(returns.worst_pct, 2)}. One value is kept for each day that TWS was connected. Money that you add or take out also changes these numbers.
    </p>
  </Card>
)

const Risk = ({ data }: { data: OwnPortfolio }) => {
  const { risk, account } = data
  if (!risk || !account) return null
  const { limits } = risk
  const part = (value: number) => (100 * value) / account.size
  return (
    <>
      <div className="grid two">
        <Card title="Risk limits">
          <Meter name="Most that all trades can lose" used={risk.risk_pct} limit={limits.all} text={`${percent(risk.risk_pct)} of ${limits.all}%`} />
          <Meter name={`Largest symbol${risk.by_symbol[0] ? `: ${risk.by_symbol[0].symbol}` : ''}`} used={risk.by_symbol[0]?.pct ?? 0} limit={limits.one} text={`${percent(risk.by_symbol[0]?.pct ?? 0)} of ${limits.one}%`} />
          <p className={risk.cash_pct < limits.cash ? 'down' : ''}>Cash: {percent(risk.cash_pct)} of the portfolio. The course keeps at least {limits.cash}%.</p>
          {account.unlimited.length > 0 && <p className="down">No limit on the loss of sold calls in {account.unlimited.join(', ')}. They are not in these numbers.</p>}
          {risk.bad_day && <p>On the worst day of 20, expect a loss of about <b>{money(risk.bad_day.loss)}</b> or more. Such days average <b>{money(risk.bad_day.beyond)}</b>.</p>}
        </Card>
        <Card title="Sensitivity">
          <Table head={['If this happens', 'The portfolio changes by']} values={[['1', risk.market_1pct], ['2', risk.theta], ['3', risk.vega]]}>
            {([['The S&P 500 rises 1%', risk.market_1pct], ['A day passes (theta)', risk.theta], ['IV rises one point (vega)', risk.vega]] as const).map(([name, value]) => (
              <tr key={name}><th scope="row">{name}</th><td className={tone(value)}>{signedMoney(value)}</td></tr>
            ))}
            </Table>
          <p>Now it behaves like {risk.delta_dollars >= 0 ? 'owning' : 'betting against'} <b>{money(Math.abs(risk.delta_dollars))}</b> of shares (delta).</p>
        </Card>
      </div>
      <div className="grid two">
        <Card title="If the market moves today">
          <Table head={['S&P 500', 'Result', 'Of portfolio']} values={risk.stress.map((s) => [s.move, s.change, s.change])}>
            {risk.stress.map((s) => <tr key={s.move}><th scope="row">{signedPercent(s.move, 0)}</th><td className={tone(s.change)}>{signedMoney(s.change)}</td><td className={tone(s.change)}>{signedPercent(part(s.change), 2)}</td></tr>)}
          </Table>
          <p className="muted">Each symbol moves by its beta, and IV rises when the market falls. A real shock can be worse.</p>
        </Card>
        <Card title="Risk by symbol">
          {risk.by_symbol.length ? (
            <Table head={['Symbol', 'Most it can lose', 'Of portfolio']} values={risk.by_symbol.map((s) => [s.symbol, s.loss, s.pct])}>
              {risk.by_symbol.map((s) => <tr key={s.symbol}><th scope="row">{s.symbol}</th><td>{money(s.loss)}</td><td className={s.pct > limits.one ? 'down' : ''}>{percent(s.pct)}</td></tr>)}
            </Table>
          ) : <p>No option trades are open.</p>}
        </Card>
      </div>
      {data.left_out.length > 0 && <p className="down">Not in the Greeks and the market tests, because the Screener has no price for them: {data.left_out.join(', ')}.</p>}
    </>
  )
}

const Results = ({ title, rows, pinned }: { title: string; rows: Record<string, OwnSummary>; pinned?: number }) => (
  <Card title={title}>
    <Table pinned={pinned} head={['Name', 'Trades', 'Win rate', 'Result', 'Average', 'Average win', 'Average loss', 'Profit factor', 'Days', 'Fees']}
      values={Object.entries(rows).map(([name, s]) => [name, s.trades, s.win_rate, s.pnl, s.average, s.average_win, s.average_loss, s.profit_factor, s.average_days, s.fees])}>
      {Object.entries(rows).map(([name, s]) => (
        <tr key={name}><th scope="row">{name}</th><td>{s.trades}</td><td>{percent(s.win_rate)}</td><td className={tone(s.pnl)}>{signedMoney(s.pnl)}</td><td className={tone(s.average)}>{signedMoney(s.average)}</td>
          <td>{money(s.average_win)}</td><td>{money(s.average_loss)}</td><td>{s.profit_factor ?? '–'}</td><td>{s.average_days}</td><td>{money(s.fees)}</td></tr>
      ))}
    </Table>
  </Card>
)

const Closed = ({ data: { closed, performance: p } }: { data: OwnPortfolio }) => (
  <>
    {p.overall && <>
      <Results title="Results by strategy" pinned={1} rows={{ 'All Trades': p.overall, ...Object.fromEntries(Object.entries(p.by_strategy).map(([id, s]) => [strategyName(id), s])) }} />
      <div className="grid two"><Results title="Results by symbol" rows={p.by_symbol} /><Results title="Results by month" rows={p.by_month} /></div>
    </>}
    <Card title={`Closed trades (${closed.length})`}>
      {closed.length ? (
        <Table head={['Symbol', 'Strategy', 'Contracts', 'Opened', 'Ended', 'How', 'Most it could lose', 'Return on risk', 'Fees', 'Result']} sortBy={4}
          values={closed.map((t) => [t.symbol, t.strategy, t.contracts, t.opened_at, t.closed_at, t.reason, t.risk, t.return_pct, t.fees, t.result])}>
          {closed.map((t) => (
            <tr key={t.symbol + t.expiration + t.closed_at}><th scope="row">{t.symbol}</th><td>{strategyName(t.strategy)}</td><td>{t.contracts}</td><td>{shortDate(t.opened_at)}</td><td>{t.closed_at && shortDate(t.closed_at)}</td>
              <td>{label(t.reason)}</td><td>{t.risk === null ? '–' : money(t.risk)}</td><td>{t.return_pct === null ? '–' : signedPercent(t.return_pct)}</td><td>{money(t.fees, 2)}</td>
              <td className={tone(t.result ?? 0)}>{t.result === null ? 'Unknown' : signedMoney(t.result)}</td></tr>
          ))}
        </Table>
      ) : <p>No trade has ended yet. Results appear here when a trade is closed or expires.</p>}
      <p className="muted">Worked out from your <Link to="/transactions">Transactions</Link>, after fees.</p>
    </Card>
  </>
)

export const Portfolio = () => {
  const { data, error, slow } = useOwner()
  if (!data) return <Loading slow={slow} error={error} />
  return (
    <div className="own">
      <Title note={<Source data={data} />}>Portfolio</Title>
      <OwnerStats data={data} />
      <Attention data={data} />
      <Positions data={data} />
      <OrderList />
      <Risk data={data} />
      <Returns data={data} />
      <Closed data={data} />
      {data.differences.length > 0 && (
        <Card title="Not explained by your transactions">
          <p>IBKR and your transactions do not show the same contracts. This is normal for trades from before the record began. Otherwise add the missing trade on the <Link to="/transactions">Transactions</Link> page.</p>
          <Table head={['Symbol', 'Expires', 'Contract', 'In IBKR', 'In transactions']} values={data.differences.map((d) => [d.symbol, d.expiration, d.strike, d.ibkr, d.written])}>
            {data.differences.map((d) => <tr key={d.symbol + d.expiration + d.right + d.strike}><th scope="row">{d.symbol}</th><td>{d.expiration ? shortDate(d.expiration) : '–'}</td><td>{d.right ? `${d.strike}${d.right}` : 'Shares'}</td><td>{d.ibkr}</td><td>{d.written}</td></tr>)}
          </Table>
        </Card>
      )}
    </div>
  )
}
