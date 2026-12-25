import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useApi } from '../api'
import { dateTime, money, percent, shortDate, signedMoney, signedPercent, titleCase, tone } from '../format'
import { useIbkr, useIbkrQuotes, type IbkrState } from '../ibkr'
import { daysTo, lean as chartLean, useStored } from '../screener'
import type { Shot, ShotQuote } from '../shot'
import {
  evaluate, fill, greeks, impliedVol, largest, recognise, startStrikes, STRATEGIES,
  type Account, type Greeks, type Leg, type Outcome, type Quote, type StrategyId,
} from '../trade'
import type { ChartData, Reading, ScreenerRow } from '../types'
import { Charts, Direction } from './Charts'
import { Orders } from './Orders'
import { Card, Stat, Table } from './ui'

type Board = { spot: number; open: boolean; quotes: Quote[] }
const GREEKS = ['delta', 'gamma', 'theta', 'vega'] as const
type Own = Partial<Record<'price' | 'iv' | keyof Greeks, number>>
/** Only what the user typed. Everything else follows the market data. `own` is by leg. */
type Typed = { spot?: number; iv?: number; expected?: number; strikes: Record<number, number>; own: Record<number, Own> }
type Check = { ok: boolean | null; name: string; text: string }

const NOTHING: Typed = { strikes: {}, own: {} }
const FEE = 0.65
const round = (value: number | null | undefined, digits: number) => (value == null || !Number.isFinite(value) ? undefined : Number(value.toFixed(digits)))
const without = <T,>(record: Record<number, T>, key: number) => Object.fromEntries(Object.entries(record).filter(([k]) => k !== String(key))) as Record<number, T>

const Field = ({ name, value, step, onChange, list, hint, signed }: {
  name: string; value: number | undefined; step: number; onChange: (value: number | undefined) => void; list?: string; hint?: string; signed?: boolean
}) => (
  <label title={hint}>{name}
    <input type="number" min={signed ? undefined : '0'} step={step} list={list} value={value ?? ''}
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
  const side = (row && chartLean(row)) ?? 'bullish'
  return (row?.iv_rank ?? 50) >= 50 ? ({ bullish: 'bull_put', bearish: 'bear_call', neutral: 'iron_condor' } as const)[side]
    : side === 'bearish' ? 'put_debit' : 'call_debit'
}

const review = (trade: Outcome, contracts: number, sells: boolean, days: number, spread: number | null, row: ScreenerRow | undefined, lean: number, chart: Reading | null): Check[] => {
  const share = trade.value / trade.maxLoss
  const earnings = daysTo(row?.earnings ?? null)
  const costs = spread === null || trade.maxProfit === Infinity ? null : (spread + trade.fees) / (trade.maxProfit + trade.fees)
  return [
    { name: 'Average result', ok: trade.value > 0,
      text: `${signedMoney(trade.value)} per contract after fees, ${signedPercent(share * 100)} of the money at risk.` },
    { name: 'Position size', ok: contracts > 0, text: contracts > 0 ? `${contracts} contract${contracts > 1 ? 's' : ''} fit your limits.` : 'Even one contract is above your limits.' },
    { name: 'Chart direction', ok: !chart || !chart.lean || !lean ? null : Math.sign(chart.lean) === lean,
      text: !chart ? 'Not known yet.' : !chart.lean ? `The chart shows ${chart.verdict === 'mixed' ? 'mixed signs' : 'no clear direction'}.` : !lean ? `The chart looks ${chart.verdict}, and this strategy needs a quiet price.` : `The chart looks ${chart.verdict}, and this strategy needs ${lean > 0 ? 'a price that does not fall' : 'a price that does not rise'}.` },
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

const Result = ({ trade, account, legs, spot, days, spread, row, sells, lean, chart }: {
  trade: Outcome; account: Account; legs: Leg[]; spot: number; days: number; spread: number | null; row: ScreenerRow | undefined; sells: boolean; lean: number; chart: Reading | null
}) => {
  const { contracts, trade: perTrade, room, limit } = largest(account, trade.maxLoss)
  const checks = review(trade, contracts, sells, days, spread, row, lean, chart)
  const answer = verdict(checks, Math.max((100 * trade.maxLoss) / account.perTrade, (100 * (trade.maxLoss + account.atRisk)) / account.total))
  const count = Math.max(contracts, 1)
  const profit = trade.maxProfit === Infinity ? 'No Limit' : money(trade.maxProfit * count)
  return (
    <>
      <section className={`verdict ${answer.tone}`} role="status"><h2>{answer.name}</h2><p>{answer.text}</p></section>
      <div className="grid stats calc">
        <Stat name="Largest position" value={`${contracts} Contract${contracts === 1 ? '' : 's'}`}
          note={limit === 'trade' ? `One trade may risk ${money(perTrade)}. One contract risks ${money(trade.maxLoss)}.` : limit === 'cash' ? `Free cash is ${money(account.cash ?? 0)}. One contract risks ${money(trade.maxLoss)}.` : `Only ${money(room)} is left under your limit for all trades. One contract risks ${money(trade.maxLoss)}.`} />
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


const pictureIn = (data: DataTransfer | null) => [...(data?.files ?? [])].find((f) => f.type.startsWith('image/'))

/** Reads a picture that was dropped or pasted anywhere on the page, or chosen as a file. */
const Screenshot = ({ onRead, message, children }: { onRead: (shot: Shot) => void; message: ReactNode; children: ReactNode }) => {
  const box = useRef<HTMLDivElement>(null)
  const [over, setOver] = useState(false)
  const [state, setState] = useState<'idle' | 'reading' | 'failed'>('idle')
  const read = useCallback(async (picture: Blob) => {
    setState('reading')
    box.current?.scrollIntoView({ block: 'nearest' })
    try {
      const [{ readWords }, { readShot }] = await Promise.all([import('../ocr'), import('../shot')])
      onRead(readShot(await readWords(picture)))
      setState('idle')
    } catch {
      setState('failed')
    }
  }, [onRead])
  useEffect(() => {
    const paste = (event: ClipboardEvent) => {
      const picture = pictureIn(event.clipboardData)
      if (!picture) return
      event.preventDefault()
      void read(picture)
    }
    const drag = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes('Files')) return
      event.preventDefault() // otherwise the browser leaves the site and opens the picture
      if (event.type === 'dragover') return setOver(true)
      setOver(false)
      const picture = pictureIn(event.dataTransfer)
      if (picture) void read(picture)
      else setState('failed')
    }
    const leave = (event: DragEvent) => { if (!event.relatedTarget) setOver(false) }
    document.addEventListener('paste', paste)
    document.addEventListener('dragover', drag)
    document.addEventListener('drop', drag)
    document.addEventListener('dragleave', leave)
    return () => {
      document.removeEventListener('paste', paste)
      document.removeEventListener('dragover', drag)
      document.removeEventListener('drop', drag)
      document.removeEventListener('dragleave', leave)
    }
  }, [read])
  return (
    <div ref={box} className={`shot${over ? ' over' : ''}`}>
      <p><b>{over ? 'Drop the picture now.' : 'Drag a screenshot from TWS to this window, or paste it with Ctrl+V.'}</b> An order fills in the strategy, expiration, strikes, prices and contracts. An option chain or the account window also works. The picture is read inside your browser and not sent anywhere.</p>
      <label className="button plain">Choose a Picture
        <input type="file" accept="image/*" onChange={(e) => {
          const picture = e.target.files?.[0]
          if (picture) void read(picture)
          e.target.value = ''
        }} />
      </label>
      <p role="status">{state === 'reading' ? 'Reading the picture. The first time takes a little longer.' : state === 'failed' ? <span className="down">The picture could not be read. Try again.</span> : message}</p>
      {children}
    </div>
  )
}

const Portfolio = ({ account, own, state, onChange, onSource }: {
  account: Account; own: boolean; state: IbkrState | undefined; onChange: (account: Account) => void; onSource: (own: boolean) => void
}) => {
  const field = (key: keyof Account, name: string, step: number) =>
    <Field name={name} step={step} value={round(account[key], 2)} onChange={(v) => onChange({ ...account, [key]: key === 'cash' ? v : v ?? 0 })} />
  const found = state?.account
  return (
    <Card title="Your portfolio" className="calc">
      <div className="filters">
        {field('size', 'Portfolio Size ($)', 500)}{field('cash', 'Free Cash ($)', 100)}{field('atRisk', 'Already at Risk ($)', 50)}
        {field('perTrade', 'Limit for One Trade (%)', 0.5)}{field('total', 'Limit for All Trades (%)', 5)}
      </div>
      {found && !own && <p>From IBKR{found.paper ? ', demo account' : ''}, {dateTime(found.at)}: {found.positions} open position{found.positions === 1 ? '' : 's'}, {money(found.cash)} in cash.{' '}
        {found.unlimited.length > 0 && <b className="down">The loss of your sold calls has no limit: {found.unlimited.join(', ')}. It is not included. </b>}
        <button className="link" onClick={() => onSource(true)}>Use My Own Numbers</button></p>}
      {found && own && <p>These are your own numbers. <button className="link" onClick={() => onSource(false)}>Take Them From IBKR</button></p>}
      <p className="muted">{state?.connected ? 'TWS is connected.' : 'TWS is not connected. To connect, open TWS and run nalpha-live.bat on your computer.'}{' '}
        Already at risk is the most your open option trades can lose. The course suggests 1% to 3% for one trade, never above 5%, and at least 40% of the portfolio in cash.</p>
    </Card>
  )
}

/** The whole calculation for one symbol: chart, portfolio, trade, result and order. */
export const TradeCalculator = ({ symbol, row }: { symbol: string; row: ScreenerRow | undefined }) => {
  const [mine, setMine] = useStored<Account>('nalpha_account', { size: 10000, atRisk: 0, perTrade: 2, total: 50 })
  const [own, setOwn] = useStored('nalpha_own_account', false)
  const [strategy, setStrategy] = useState<StrategyId>(() => fitting(row))
  const [day, setDay] = useState('')
  const [typed, setTyped] = useState<Typed>(NOTHING)
  const [shot, setShot] = useState<ShotQuote[]>([])
  const [message, setMessage] = useState<ReactNode>(null)
  const [undated, setUndated] = useState(false) // the last picture had no usable expiration
  /** What the last picture said about the order. `at` makes the order form start again for each picture. */
  const [asked, setAsked] = useState<{ at: number; contracts?: number; limit?: number; review: boolean }>({ at: 0, review: false })
  const { data: state } = useIbkr()
  const picture = useApi<ChartData>(`/chart/${symbol}`)
  const dates = useApi<string[]>(`/options/${symbol}`)
  const real = own ? null : state?.account
  const account: Account = real ? { ...mine, size: real.size, cash: real.free, atRisk: real.at_risk } : mine

  const listed = (dates.data ?? []).filter((d) => (daysTo(d) ?? 0) > 0)
  const expiration = day || (listed.length ? listed.reduce((a, b) => (Math.abs(daysTo(b)! - 35) < Math.abs(daysTo(a)! - 35) ? b : a)) : '')
  const chain = useApi<Board>(expiration && listed.includes(expiration) ? `/options/${symbol}/${expiration}` : null)
  const board = chain.data
  const days = daysTo(expiration || null) ?? 0
  const shape = STRATEGIES[strategy]
  // Strikes that are in the picture come first, because their prices are known.
  const pictured = shot.flatMap((q): Quote[] => {
    const vol = q.iv !== undefined ? q.iv / 100 : board?.quotes.find((other) => other[0] === q.right && other[1] === q.strike)?.[4]
    return q.right && vol && q.bid !== undefined && q.ask !== undefined ? [[q.right, q.strike, q.bid, q.ask, vol]] : []
  })
  const price = board?.spot ?? row?.last
  const first = price && days > 0 && pictured.length ? startStrikes(strategy, pictured, price, days / 365) : []
  const start = first.length && first.every((s) => s !== undefined) ? first
    : board && days > 0 ? startStrikes(strategy, board.quotes, board.spot, days / 365) : []
  const strikes = shape.legs.map((_, i) => typed.strikes[i] ?? start[i])
  const ibkr = useIbkrQuotes(Boolean(state?.connected), symbol, expiration,
    strikes.every((s) => s !== undefined && s > 0) ? [...new Set(shape.legs.map(([right], i) => right + strikes[i]))].sort().join(',') : '')

  const spot = typed.spot ?? round(ibkr.quotes?.spot, 2) ?? board?.spot ?? row?.last ?? undefined
  const market = typed.iv ?? round(((board && atTheMoney(board)) ?? (row?.iv == null ? NaN : row.iv / 100)) * 100, 1)
  const expected = typed.expected ?? (market === undefined ? undefined : round(row?.realized == null ? market : (market + row.realized) / 2, 1))
  const t = days / 365
  const legs = shape.legs.map(([right, side], i) => {
    const strike = strikes[i]
    const seen = shot.find((q) => (q.right === right || q.right === null) && q.strike === strike)
    const live = ibkr.quotes?.legs[right + strike]
    const late = board?.quotes.find((q) => q[0] === right && q[1] === strike)
    const from = seen?.bid !== undefined && seen.ask !== undefined ? { name: 'Screenshot', bid: seen.bid, ask: seen.ask }
      : live?.bid && live.ask ? { name: 'IBKR', bid: live.bid, ask: live.ask } : late ? { name: 'Yahoo', bid: late[2], ask: late[3] } : undefined
    const mineHere = typed.own[i] ?? {}
    const price = mineHere.price ?? (from && round(fill([right, 0, from.bid, from.ask, 0], side), 2))
    // A price outside the quote means the quote is old, so then the price decides the volatility.
    const moved = mineHere.price !== undefined && (!from || mineHere.price < from.bid || mineHere.price > from.ask)
    const known = mineHere.iv !== undefined ? mineHere.iv / 100 : seen?.iv !== undefined ? seen.iv / 100 : undefined
    const vol = known ?? (moved && price !== undefined && spot && strike && t > 0 ? impliedVol(right, price, spot, strike, t) ?? undefined : live?.iv ?? late?.[4])
    const model = vol && spot && strike && t > 0 ? greeks(right, spot, strike, t, vol) : undefined
    const all = Object.fromEntries(GREEKS.map((g) => [g, mineHere[g] ?? seen?.[g] ?? (moved ? undefined : live?.[g]) ?? model?.[g]])) as Partial<Greeks>
    const checked = mineHere.price ?? (seen && from?.name === 'Screenshot' ? (from.bid + from.ask) / 2 : undefined)
    const odd = checked !== undefined && late && Math.abs(checked - (late[2] + late[3]) / 2) > Math.max(0.4 * late[3], 0.1)
    return { right, side, strike, price, vol, from, odd, greeks: all }
  })
  const reset = () => {
    setTyped(NOTHING)
    setShot([])
    setMessage(null)
    setAsked({ at: Date.now(), review: false })
  }
  const pickDay = (value: string) => {
    setDay(value)
    // The date that was missing in a picture completes it. Any other change of date makes its prices wrong.
    if (undated) setUndated(false)
    else reset()
  }
  const type = (i: number, key: keyof Own, value: number | undefined) => {
    const { [key]: _, ...others } = typed.own[i] ?? {}
    setTyped({ ...typed, own: { ...typed.own, [i]: value === undefined ? others : { ...others, [key]: value } } })
  }

  const onRead = (found: Shot) => {
    const said: string[] = []
    const warn: string[] = []
    if (found.tickers.length && !found.tickers.includes(symbol)) {
      // Filling another symbol's strikes into this window could end as a wrong order.
      setMessage(<span className="down">This picture shows {[...new Set(found.tickers)].join(', ')}, but this window is for {symbol}. Nothing was filled in.</span>)
      return
    }
    if (found.account.size || found.account.cash) {
      setMine({ ...account, size: found.account.size ?? account.size, cash: found.account.cash ?? account.cash })
      setOwn(true)
      said.push(`your portfolio${found.account.size ? ` of ${money(found.account.size)}` : ''}${found.account.cash ? ` with ${money(found.account.cash)} free` : ''}`)
    }
    if (found.quotes.length) {
      // Some screens show 23.1% and others 0.231.
      setShot(found.quotes.map((q) => ({ ...q, iv: q.iv === undefined ? undefined : q.iv > 3 ? q.iv : q.iv * 100 })))
      const own = new Set(found.quotes.map((q) => q.strike))
      said.push(`${found.quotes.length} option quotes, strikes ${Math.min(...own)} to ${Math.max(...own)}. Legs with these strikes use their prices. A chain does not show which trade you want, so choose the strategy below`)
    }
    const { combo } = found
    const trade = combo ? { id: combo.id, legs: STRATEGIES[combo.id].legs.map((_, i): { strike: number; price?: number } => ({ strike: combo.strikes[i] })) }
      : found.legs.length ? recognise(found.legs) : undefined
    if (trade || found.quotes.length) {
      const day = found.expiration && (listed.includes(found.expiration) || !listed.length) ? found.expiration : undefined
      setUndated(!day)
      if (day) {
        setDay(day)
        said.push(`the expiration ${shortDate(day)}`)
      } else warn.push(found.expiration ? `The expiration ${shortDate(found.expiration)} in the picture is not in the list of ${symbol}. Choose it yourself.` : 'No expiration was found in the picture. Choose it yourself.')
    }
    if (trade) {
      const dated = Boolean(found.expiration && (listed.includes(found.expiration) || !listed.length))
      setStrategy(trade.id)
      setShot([])
      setTyped({ ...NOTHING, spot: typed.spot, strikes: Object.fromEntries(trade.legs.map((l, i) => [i, l.strike])),
        own: Object.fromEntries(trade.legs.map((l, i) => [i, l.price === undefined ? {} : { price: l.price }])) })
      const priced = found.limit !== undefined || trade.legs.every((l) => l.price !== undefined)
      if (!priced) warn.push('No price was found in the picture, so the prices are from the market.')
      if (!found.tickers.length) warn.push(`No symbol was found in the picture. Make sure it is ${symbol}.`)
      setAsked({ at: Date.now(), contracts: found.contracts, limit: found.limit, review: dated && priced && found.tickers.length > 0 })
      said.push(`a ${titleCase(STRATEGIES[trade.id].name)}, strikes ${[...new Set(trade.legs.map((l) => l.strike))].join(' / ')}${found.contracts ? `, ${found.contracts} contract${found.contracts > 1 ? 's' : ''}` : ''}${found.limit !== undefined ? `, limit ${found.limit.toFixed(2)}` : ''}`)
    }
    setMessage(said.length ? <><span className="up">Found {said.join('; ')}.</span>{warn.map((w) => <b key={w} className="down"> {w}</b>)} Check every number against the picture before you approve.</>
      : found.legs.length ? <span className="down">{found.legs.length} option{found.legs.length > 1 ? 's were' : ' was'} found, but together they are not one of the strategies here.</span>
        : <span className="down">No option data was found. Crop the picture to the order or the table, and include the header row of a table.</span>)
  }

  const ready = legs.every((l) => l.strike !== undefined && l.price !== undefined)
  const final = legs.map(({ right, side, strike, price, vol }) => ({ right, side, strike, price, vol })) as Leg[]
  const result = !expiration ? 'Choose an expiration.' : !ready ? 'Fill in every strike and price.'
    : evaluate({ legs: final, spot: spot ?? 0, days, iv: (market ?? 0) / 100, expected: (expected ?? 0) / 100, fee: FEE })
  // With limit orders, entering and leaving each cost about a quarter of the gap between bid and ask.
  const spread = legs.every((l) => l.from) ? legs.reduce((sum, l) => sum + (l.from!.ask - l.from!.bid) * 50, 0) : null
  const waiting = (!dates.data && !dates.error) || (expiration !== '' && listed.includes(expiration) && !board && !chain.error)
  const problem = dates.error ?? chain.error
  const size = typeof result === 'object' ? largest(account, result.maxLoss) : null
  const count = Math.max(size?.contracts ?? 1, 1)
  const total = (g: keyof Greeks) => (legs.every((l) => l.greeks[g] !== undefined) ? legs.reduce((sum, l) => sum + l.side * l.greeks[g]!, 0) * 100 * count : null)
  const sums = { delta: total('delta'), gamma: total('gamma'), theta: total('theta'), vega: total('vega') }
  const reading = picture.data?.reading ?? null
  const cash = account.cash === undefined ? '' : `You have ${money(account.cash)} of free cash, ${percent((100 * account.cash) / Math.max(account.size, 1), 0)} of the portfolio.${
    typeof result === 'object' ? ` This trade would tie up ${money(result.maxLoss * count)} of it.` : ''}`
  const changed = shot.length > 0 || (typed.spot ?? typed.iv ?? typed.expected) !== undefined || Object.keys(typed.strikes).length > 0 || Object.values(typed.own).some((o) => Object.keys(o).length)

  return (
    <>
      <Card title="Chart" className="calc">
        {picture.data ? <Charts data={picture.data} /> : <p role="status">{picture.error ?? 'Loading the candles.'}</p>}
      </Card>
      {picture.data && <Card title="Direction" className="calc"><Direction reading={reading} cash={cash} /></Card>}
      <Portfolio account={account} own={own} state={state} onSource={(value) => {
        if (value) setMine(account)
        setOwn(value)
      }} onChange={(value) => {
        setMine(value)
        // Limits are always the user's own. Changing a number that came from IBKR takes over all of them.
        if (value.size !== account.size || value.cash !== account.cash || value.atRisk !== account.atRisk) setOwn(true)
      }} />
      <Card title={<>The Trade <span className="accent">· {symbol} {row?.name}</span></>} className="calc">
        <Screenshot onRead={onRead} message={message}>
          {typeof result === 'string' || !spot ? <p className="muted">{waiting ? 'Loading option prices.' : result as string}</p>
            : <Orders key={`${strategy}|${expiration}|${strikes.join()}|${asked.at}`} symbol={symbol} strategy={strategy} expiration={expiration} legs={final} net={result.net} loss={result.maxLoss - result.fees}
              most={size?.contracts ?? 0} open={board?.open ?? true} state={state} asked={asked}
              warnings={[...(legs.some((l) => l.odd) ? ['A price here is very different from Yahoo. Check it.'] : []), ...(result.value <= 0 ? ['By these numbers the trade loses money on average.'] : [])]} />}
        </Screenshot>
        <div className="filters">
          <label>Strategy
            <select value={strategy} onChange={(e) => {
              setStrategy(e.target.value as StrategyId)
              setTyped({ ...typed, strikes: {}, own: {} })
            }}>
              {Object.entries(STRATEGIES).map(([id, s]) => <option key={id} value={id}>{titleCase(s.name)}</option>)}
            </select>
          </label>
          <label>Expiration
            {listed.length ? (
              <select value={expiration} onChange={(e) => pickDay(e.target.value)}>
                {listed.map((d) => <option key={d} value={d}>{shortDate(d)} ({daysTo(d)} days)</option>)}
              </select>
            ) : <input type="date" value={day} onChange={(e) => pickDay(e.target.value)} />}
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
              <Field name="Strike" step={0.5} value={l.strike} list={`strikes-${l.right}`} onChange={(v) =>
                setTyped({ ...typed, strikes: v === undefined ? without(typed.strikes, i) : { ...typed.strikes, [i]: v }, own: without(typed.own, i) })} />
              <Field name="Price ($)" step={0.01} value={l.price} onChange={(v) => type(i, 'price', v)} />
              <Field name="IV (%)" step={0.5} value={round(l.vol && l.vol * 100, 1)} onChange={(v) => type(i, 'iv', v)} />
              {GREEKS.map((g) => <Field key={g} name={titleCase(g)} step={g === 'gamma' ? 0.001 : 0.01} signed value={round(l.greeks[g], g === 'gamma' ? 4 : 3)} onChange={(v) => type(i, g, v)} />)}
              <span className="muted">{l.from ? `${l.from.name}: bid ${l.from.bid.toFixed(2)}, ask ${l.from.ask.toFixed(2)}` : waiting ? 'Loading quotes' : 'No quote. Type the price.'}
                {l.odd && <b className="down"> Very different from Yahoo. Check it.</b>}</span>
            </div>
          ))}
        </div>
        {(['C', 'P'] as const).map((right) => (
          <datalist key={right} id={`strikes-${right}`}>{board?.quotes.filter((q) => q[0] === right).map((q) => <option key={q[1]} value={q[1]} />)}</datalist>
        ))}
        {typeof result === 'object' && <p><b>{result.net >= 0 ? 'You receive' : 'You pay'} {money(Math.abs(result.net))} per contract.</b> Fees to open and close: {money(result.fees, 2)}.</p>}
        {sums.delta !== null && sums.theta !== null && sums.vega !== null && sums.gamma !== null && (
          <p>For {count} contract{count > 1 ? 's' : ''}: a $1 rise in the stock changes the trade by about <b>{signedMoney(sums.delta)}</b> (delta), a day that passes by <b>{signedMoney(sums.theta)}</b> (theta),
            and one more point of IV by <b>{signedMoney(sums.vega)}</b> (vega). Each $1 of movement changes delta by {sums.gamma.toFixed(1)} (gamma).</p>
        )}
        <p className="muted">
          {problem ? `${problem}. ` : board && !board.open ? 'The market is closed, so these are the last quotes. ' : ''}
          {ibkr.quotes ? `Quotes and Greeks from IBKR, ${ibkr.quotes.live ? 'live' : 'about 15 minutes late because the account has no data subscription'}. `
            : ibkr.waiting ? 'Asking TWS for quotes and Greeks. Until then, these are from Yahoo. ' : 'Yahoo quotes are about 15 minutes late. '}
          Compare the prices with TWS before you decide.{' '}
          {changed && <button className="link" onClick={reset}>Back to Market Data</button>}
        </p>
      </Card>
      {typeof result === 'string' || !spot
        ? <Card className="calc"><p role="status">{waiting ? 'Loading option prices.' : result as string}</p></Card>
        : <>
          <Result trade={result} account={account} legs={final} spot={spot} days={days} spread={spread} row={row} sells={shape.kind === 'credit'} lean={shape.lean} chart={reading} />
        </>}
      <Card title="How to read it" className="calc">
        <ul className="plain">
          <li>The chances and the average assume that you hold to expiration, and that the symbol moves as much as you expect. They are estimates, not a forecast.</li>
          <li>With an expected movement equal to IV, almost every trade averages a small loss, because of the costs. A seller needs calmer days than the options expect, and a buyer needs wilder ones.</li>
          <li>A high chance of profit is not a good trade by itself. A spread that wins 80% of the time still loses money if the losses are more than four times the wins.</li>
          <li>Only strategies with a limited loss are here. Nothing on this page is advice, and an order leaves only after you approve its summary.</li>
        </ul>
      </Card>
    </>
  )
}
