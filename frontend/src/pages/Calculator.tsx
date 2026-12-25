import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useApi } from '../api'
import { Card, Loading, Stat, Table, Title } from '../components/ui'
import { money, percent, shortDate, signedMoney, signedPercent, titleCase, tone } from '../format'
import { daysTo, lean, useStored } from '../screener'
import { evaluate, fill, largest, startStrikes, STRATEGIES, type Account, type Leg, type Outcome, type Quote, type StrategyId } from '../trade'
import type { ScreenerData, ScreenerRow } from '../types'

type Board = { spot: number; open: boolean; quotes: Quote[] }
/** Only what the user typed. Everything else follows the market data. */
type Typed = { spot?: number; iv?: number; expected?: number; strikes: Record<number, number>; prices: Record<number, number> }
type Check = { ok: boolean | null; name: string; text: string }

const NOTHING: Typed = { strikes: {}, prices: {} }
const FEE = 0.65
const round = (value: number | undefined, digits: number) => (value === undefined ? undefined : Number(value.toFixed(digits)))

const Field = ({ name, value, step, onChange, list, hint }: {
  name: string; value: number | undefined; step: number; onChange: (value: number | undefined) => void; list?: string; hint?: string
}) => (
  <label title={hint}>{name}
    <input type="number" min="0" step={step} list={list} value={value ?? ''}
      onChange={(e) => onChange(e.target.value === '' ? undefined : Number(e.target.value))} />
  </label>
)

/** IV at the current price: the call and the put nearest to it. */
const atTheMoney = ({ quotes, spot }: Board) => {
  const sides = (['C', 'P'] as const).flatMap((right) => {
    const near = quotes.filter((q) => q[0] === right).sort((a, b) => Math.abs(a[1] - spot) - Math.abs(b[1] - spot))[0]
    return near && Math.abs(near[1] / spot - 1) < 0.03 ? [near[4]] : []
  })
  return sides.length ? sides.reduce((a, b) => a + b, 0) / sides.length : undefined
}

const fitting = (row: ScreenerRow | undefined): StrategyId => {
  const side = (row && lean(row)) ?? 'bullish'
  return (row?.iv_rank ?? 50) >= 50 ? ({ bullish: 'bull_put', bearish: 'bear_call', neutral: 'iron_condor' } as const)[side]
    : side === 'bearish' ? 'put_debit' : 'call_debit'
}

const review = (trade: Outcome, contracts: number, sells: boolean, days: number, spread: number | null, row: ScreenerRow | undefined): Check[] => {
  const share = trade.value / trade.maxLoss
  const earnings = daysTo(row?.earnings ?? null)
  const costs = spread === null || trade.maxProfit === Infinity ? null : (spread + trade.fees) / (trade.maxProfit + trade.fees)
  return [
    { name: 'Average result', ok: trade.value > 0,
      text: `${signedMoney(trade.value)} per contract after fees, ${signedPercent(share * 100)} of the money at risk.` },
    { name: 'Position size', ok: contracts > 0, text: contracts > 0 ? `${contracts} contract${contracts > 1 ? 's' : ''} fit your limits.` : 'Even one contract is above your limits.' },
    { name: 'IV Rank', ok: row?.iv_rank == null ? null : sells === row.iv_rank >= 50,
      text: row?.iv_rank == null ? 'Not known for this symbol.' : `${row.iv_rank}. ${sells ? 'Selling options favours 50 or more.' : 'Buying options favours less than 50.'}` },
    { name: 'Liquidity', ok: row?.liquidity == null ? null : row.liquidity >= 3, text: row?.liquidity == null ? 'Not known for this symbol.' : `${row.liquidity} of 5 bars.` },
    { name: 'Costs', ok: costs === null ? null : costs <= 0.2,
      text: costs === null ? 'Not known without quotes, or no maximum profit to compare with.' : `The bid-ask gap and the fees take about ${percent(costs * 100, 0)} of the maximum profit. Up to 20% passes.` },
    { name: 'Earnings', ok: earnings === null || earnings < 0 ? (row?.kind === 'etf' || row?.kind === 'index' ? true : null) : earnings > days,
      text: earnings === null || earnings < 0 ? (row?.kind === 'stock' ? 'No date known.' : 'This symbol has no earnings.') : `In ${earnings} days, ${earnings > days ? 'after' : 'before'} expiration.` },
  ]
}

const verdict = (checks: Check[], needs: number) => {
  if (!checks[0].ok) return { tone: 'bad', name: 'Not Worth it by These Numbers', text: 'On average this trade loses money after costs, even if some of them win.' }
  if (!checks[1].ok) return { tone: 'bad', name: 'Too Large for Your Portfolio', text: `One contract fits a portfolio of ${money(needs)} or more. Use narrower strikes, a cheaper symbol, or skip it.` }
  const failed = checks.filter((c) => c.ok === false).map((c) => c.name)
  return failed.length ? { tone: 'mixed', name: 'Positive, but With Warnings', text: `The average is positive. Look again at: ${failed.join(', ')}.` }
    : { tone: 'good', name: 'Passes the Checks', text: 'The average is positive and no check failed. It can still lose the full amount at risk.' }
}

const MOVES = [-15, -10, -5, -2, 0, 2, 5, 10, 15]

const Result = ({ trade, account, legs, spot, days, spread, row, sells }: {
  trade: Outcome; account: Account; legs: Leg[]; spot: number; days: number; spread: number | null; row: ScreenerRow | undefined; sells: boolean
}) => {
  const { contracts, trade: perTrade, room, limit } = largest(account, trade.maxLoss)
  const checks = review(trade, contracts, sells, days, spread, row)
  const answer = verdict(checks, Math.max((100 * trade.maxLoss) / account.perTrade, (100 * (trade.maxLoss + account.atRisk)) / account.total))
  const count = Math.max(contracts, 1)
  const profit = trade.maxProfit === Infinity ? 'No Limit' : money(trade.maxProfit * count)
  return (
    <>
      <section className={`verdict ${answer.tone}`} role="status"><h2>{answer.name}</h2><p>{answer.text}</p></section>
      <div className="grid stats calc">
        <Stat name="Largest position" value={`${contracts} Contract${contracts === 1 ? '' : 's'}`}
          note={limit === 'trade' ? `One trade may risk ${money(perTrade)}. One contract risks ${money(trade.maxLoss)}.` : `Only ${money(room)} is left under your limit for all trades. One contract risks ${money(trade.maxLoss)}.`} />
        <Stat name="Chance of any profit" value={percent(trade.chance * 100, 0)}
          note={trade.maxProfit === Infinity ? 'If held to expiration.' : `If every trade ended at a limit, you would need ${percent(trade.needed * 100, 0)} wins to break even.`} />
        <Stat name="Average result" tone={tone(trade.value)} value={signedMoney(trade.value * count)}
          note={`For ${count} contract${count > 1 ? 's' : ''}, over many trades like this one.`} />
        <Stat name="Maximum profit" tone="up" value={profit} note={trade.chanceMaxProfit > 0 ? `Chance: ${percent(trade.chanceMaxProfit * 100, 0)}.` : 'Reached only at one price, or never capped.'} />
        <Stat name="Maximum loss" tone="down" value={money(-trade.maxLoss * count)}
          note={`Chance: ${percent(trade.chanceMaxLoss * 100, 0)}. That is ${percent((100 * trade.maxLoss * count) / account.size)} of your portfolio.`} />
        <Stat name={trade.breakEvens.length > 1 ? 'Break-even prices' : 'Break-even price'} value={trade.breakEvens.map((b) => b.toFixed(2)).join(' / ')}
          note={trade.breakEvens.map((b) => `${signedPercent((100 * b) / spot - 100)} from today`).join(' / ')} />
      </div>
      <div className="grid two calc">
        <Card title="Checks">
          <ul className="review">{checks.map((c) => (
            <li key={c.name}><b className={c.ok === null ? '' : c.ok ? 'up' : 'down'}>{c.ok === null ? 'Unknown' : c.ok ? 'Pass' : 'Fail'}</b><span><strong>{titleCase(c.name)}</strong> {c.text}</span></li>
          ))}</ul>
        </Card>
        <Card title="Result at expiration">
          <Table head={['Price move', 'Price', 'Result', 'Of portfolio']} values={MOVES.map((m) => {
            const result = trade.at(spot * (1 + m / 100)) * count
            return [m, spot * (1 + m / 100), result, result / account.size]
          })}>
            {MOVES.map((m) => {
              const result = trade.at(spot * (1 + m / 100)) * count
              return <tr key={m}><th scope="row">{signedPercent(m, 0)}</th><td>{(spot * (1 + m / 100)).toFixed(2)}</td><td className={tone(result)}>{signedMoney(result)}</td><td className={tone(result)}>{signedPercent((100 * result) / account.size, 2)}</td></tr>
            })}
          </Table>
          <p className="muted">For {count} contract{count > 1 ? 's' : ''} of {legs.length} leg{legs.length > 1 ? 's' : ''}, fees included.</p>
        </Card>
      </div>
    </>
  )
}

const Trade = ({ symbol, row, account }: { symbol: string; row: ScreenerRow | undefined; account: Account }) => {
  const [strategy, setStrategy] = useState<StrategyId>(() => fitting(row))
  const [day, setDay] = useState('')
  const [typed, setTyped] = useState<Typed>(NOTHING)
  const dates = useApi<string[]>(`/options/${symbol}`)
  const listed = (dates.data ?? []).filter((d) => (daysTo(d) ?? 0) > 0)
  const expiration = day || (listed.length ? listed.reduce((a, b) => (Math.abs(daysTo(b)! - 35) < Math.abs(daysTo(a)! - 35) ? b : a)) : '')
  const chain = useApi<Board>(expiration && listed.includes(expiration) ? `/options/${symbol}/${expiration}` : null)
  const board = chain.data
  const days = daysTo(expiration || null) ?? 0

  const shape = STRATEGIES[strategy]
  const spot = typed.spot ?? board?.spot ?? row?.last ?? undefined
  const iv = typed.iv ?? round(((board && atTheMoney(board)) ?? (row?.iv == null ? NaN : row.iv / 100)) * 100, 1)
  const market = iv !== undefined && Number.isFinite(iv) ? iv : undefined
  const expected = typed.expected ?? (market === undefined ? undefined : round(row?.realized == null ? market : (market + row.realized) / 2, 1))
  const start = board && days > 0 ? startStrikes(strategy, board.quotes, board.spot, days / 365) : []
  const legs = shape.legs.map(([right, side], i) => {
    const strike = typed.strikes[i] ?? start[i]
    const quote = board?.quotes.find((q) => q[0] === right && q[1] === strike)
    return { right, side, strike, quote, price: typed.prices[i] ?? (quote && round(fill(quote, side), 2)) }
  })
  const reset = () => setTyped(NOTHING)
  const ready = legs.every((l) => l.strike !== undefined && l.price !== undefined)
  const result = !expiration ? 'Choose an expiration.' : !ready ? 'Fill in every strike and price.'
    : evaluate({ legs: legs as Leg[], spot: spot ?? 0, days, iv: (market ?? 0) / 100, expected: (expected ?? 0) / 100, fee: FEE })
  // With limit orders, entering and leaving each cost about a quarter of the gap between bid and ask.
  const spread = legs.every((l) => l.quote) ? legs.reduce((sum, l) => sum + (l.quote![3] - l.quote![2]) * 50, 0) : null
  const waiting = (!dates.data && !dates.error) || (expiration !== '' && listed.includes(expiration) && !board && !chain.error)
  const problem = dates.error ?? chain.error

  return (
    <>
      <Card title={<>The Trade <span className="accent">· {symbol} {row?.name}</span></>} className="calc">
        <div className="filters">
          <label>Strategy
            <select value={strategy} onChange={(e) => { setStrategy(e.target.value as StrategyId); setTyped({ ...typed, strikes: {}, prices: {} }) }}>
              {Object.entries(STRATEGIES).map(([id, s]) => <option key={id} value={id}>{titleCase(s.name)}</option>)}
            </select>
          </label>
          <label>Expiration
            {listed.length ? (
              <select value={expiration} onChange={(e) => { setDay(e.target.value); reset() }}>
                {listed.map((d) => <option key={d} value={d}>{shortDate(d)} ({daysTo(d)} days)</option>)}
              </select>
            ) : <input type="date" value={day} onChange={(e) => { setDay(e.target.value); reset() }} />}
          </label>
          <Field name="Stock Price ($)" step={0.01} value={spot} onChange={(v) => setTyped({ ...typed, spot: v })} />
          <Field name="IV (%)" step={0.5} value={market} hint="How much the options expect the symbol to move in a year" onChange={(v) => setTyped({ ...typed, iv: v })} />
          <Field name="Movement You Expect (%)" step={0.5} value={expected} hint="Starts halfway between IV and how much the symbol really moved lately" onChange={(v) => setTyped({ ...typed, expected: v })} />
        </div>
        <p>{shape.view} {shape.kind === 'credit' ? 'You are paid when you open it.' : 'You pay when you open it.'}</p>
        <div className="legs">
          {legs.map((l, i) => (
            <div key={`${strategy}-${i}`} className="leg">
              <b>{l.side === 1 ? 'Buy' : 'Sell'} {l.right === 'C' ? 'Call' : 'Put'}</b>
              <Field name="Strike" step={0.5} value={l.strike} list={`strikes-${l.right}`}
                onChange={(v) => {
                  const { [i]: _, ...strikes } = typed.strikes
                  const { [i]: __, ...prices } = typed.prices
                  setTyped({ ...typed, strikes: v === undefined ? strikes : { ...strikes, [i]: v }, prices })
                }} />
              <Field name="Price ($)" step={0.01} value={l.price} onChange={(v) => {
                const { [i]: _, ...prices } = typed.prices
                setTyped({ ...typed, prices: v === undefined ? prices : { ...prices, [i]: v } })
              }} />
              <span className="muted">{l.quote ? `Bid ${l.quote[2].toFixed(2)}, ask ${l.quote[3].toFixed(2)}` : waiting ? 'Loading quotes' : 'No quote. Type the price.'}</span>
            </div>
          ))}
        </div>
        {(['C', 'P'] as const).map((right) => (
          <datalist key={right} id={`strikes-${right}`}>{board?.quotes.filter((q) => q[0] === right).map((q) => <option key={q[1]} value={q[1]} />)}</datalist>
        ))}
        {typeof result === 'object' && <p><b>{result.net >= 0 ? 'You receive' : 'You pay'} {money(Math.abs(result.net))} per contract.</b> Fees to open and close: {money(result.fees, 2)}.</p>}
        <p className="muted">
          {problem ? `${problem}. ` : board && !board.open ? 'The market is closed, so these are the last quotes. ' : ''}
          Yahoo quotes are about 15 minutes late. Replace the prices with the ones you see in TWS before you decide.{' '}
          {(typed.spot ?? typed.iv ?? typed.expected) !== undefined || Object.keys(typed.strikes).length + Object.keys(typed.prices).length > 0
            ? <button className="link" onClick={reset}>Back to Market Data</button> : null}
        </p>
      </Card>
      {typeof result === 'string'
        ? <Card className="calc"><p role="status">{waiting ? 'Loading option prices.' : result}</p></Card>
        : <Result trade={result} account={account} legs={legs as Leg[]} spot={spot!} days={days} spread={spread} row={row} sells={shape.kind === 'credit'} />}
    </>
  )
}

export const Calculator = () => {
  const [params, setParams] = useSearchParams()
  const { data, error, slow } = useApi<ScreenerData>('/screener')
  const [account, setAccount] = useStored<Account>('nalpha_account', { size: 10000, atRisk: 0, perTrade: 2, total: 50 })
  const [text, setText] = useState('')
  if (!data) return <Loading slow={slow} error={error} />
  const symbol = data.rows.find((r) => r.symbol === params.get('symbol')?.toUpperCase())?.symbol ?? 'SPY'
  const field = (key: keyof Account, name: string, step: number) =>
    <Field name={name} step={step} value={account[key]} onChange={(v) => setAccount({ ...account, [key]: v ?? 0 })} />
  const choose = (value: string) => {
    setText(value)
    const found = data.rows.find((r) => r.symbol === value.trim().toUpperCase())
    if (found) setParams({ symbol: found.symbol }, { replace: true })
  }
  return (
    <>
      <Title note="Enter your portfolio and a trade. See how large it may be, what the chances are, and whether it pays.">Calculator</Title>
      <Card title="Your portfolio" className="calc">
        <div className="filters">
          {field('size', 'Portfolio Size ($)', 500)}
          {field('atRisk', 'Already at Risk ($)', 50)}
          {field('perTrade', 'Limit for One Trade (%)', 0.5)}
          {field('total', 'Limit for All Trades (%)', 5)}
          <label>Symbol
            <input type="search" list="symbols" placeholder={symbol} value={text} onChange={(e) => choose(e.target.value)} onBlur={() => setText('')} />
            <datalist id="symbols">{data.rows.map((r) => <option key={r.symbol} value={r.symbol}>{r.name}</option>)}</datalist>
          </label>
        </div>
        <p className="muted">Already at risk is the sum of the maximum losses of your open trades. The course suggests 1% to 3% for one trade, never above 5%, and at least 40% of the portfolio in cash.</p>
      </Card>
      <Trade key={symbol} symbol={symbol} row={data.rows.find((r) => r.symbol === symbol)} account={account} />
      <Card title="How to read it" className="calc">
        <ul className="plain">
          <li>The chances and the average assume that you hold to expiration, and that the symbol moves as much as you expect. They are estimates, not a forecast.</li>
          <li>With an expected movement equal to IV, almost every trade averages a small loss, because of the costs. A seller needs calmer days than the options expect, and a buyer needs wilder ones.</li>
          <li>A high chance of profit is not a good trade by itself. A spread that wins 80% of the time still loses money if the losses are more than four times the wins.</li>
          <li>Only strategies with a limited loss are here. The page cannot send orders and does not give advice. <Link to="/screener">Back to the Screener</Link></li>
        </ul>
      </Card>
    </>
  )
}
