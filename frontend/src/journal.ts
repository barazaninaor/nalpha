import type { Shot, ShotLeg } from './shot'
import { recognise, STRATEGIES, type Right, type StrategyId } from './trade.ts'

/** What the form on the Transactions page can write down. Closing a trade reverses every leg. */
const SINGLE = { short_put: { name: 'Short put', kind: 'credit', legs: [['P', -1]] }, short_call: { name: 'Short call', kind: 'credit', legs: [['C', -1]] } } as const
export const TRADES: Record<string, { name: string; kind: 'credit' | 'debit'; legs: readonly (readonly [Right, 1 | -1])[] }> = { ...STRATEGIES, ...SINGLE }
const FEE = 0.65 // a contract of one leg, like the Calculator

export type Draft = {
  symbol: string; strategy: string; closing: boolean; expiration: string; traded_on: string
  contracts?: number; price?: number; fees?: number; strikes: (number | undefined)[]; prices: (number | undefined)[]
}
export const emptyDraft = (day: string): Draft =>
  ({ symbol: '', strategy: 'bull_put', closing: false, expiration: '', traded_on: day, contracts: 1, strikes: [], prices: [] })
/** Whether money normally comes in. The price is positive then. */
export const receives = ({ strategy, closing }: Pick<Draft, 'strategy' | 'closing'>) => (TRADES[strategy].kind === 'credit') !== closing
export const feesOf = ({ strategy, contracts = 0 }: Pick<Draft, 'strategy' | 'contracts'>) =>
  Math.round(100 * FEE * TRADES[strategy].legs.length * contracts) / 100
const cents = (value: number) => Math.round(value * 10_000) / 10_000

/** What still has to be filled in before the trade can be written down. */
export const missing = (d: Draft, symbols: string[]) => [
  ...(symbols.includes(d.symbol) ? [] : ['symbol']), ...(d.expiration ? [] : ['expiration']),
  ...(TRADES[d.strategy].legs.every((_, i) => (d.strikes[i] ?? 0) > 0) ? [] : ['strikes']),
  ...(d.contracts ? [] : ['contracts']), ...(d.price === undefined ? ['price'] : []), ...(d.traded_on ? [] : ['day']),
]

/** The request for the server. */
export const toEntry = (d: Draft) => ({
  symbol: d.symbol, strategy: d.strategy, closing: d.closing, expiration: d.expiration, traded_on: d.traded_on,
  contracts: d.contracts!, price: d.price!, fees: d.fees ?? feesOf(d),
  legs: TRADES[d.strategy].legs.map(([right, side], i) => ({ right, side: (d.closing ? -side : side) as 1 | -1, strike: d.strikes[i]!, price: d.prices[i] ?? null })),
})

const flip = <T extends { side: 1 | -1 }>(legs: T[]) => legs.map((l) => ({ ...l, side: -l.side as 1 | -1 }))
type Held = { symbol: string; expiration: string | null; legs: { right: string; strike: number; quantity: number }[] }

/** A draft from a picture. An order that reverses an open position is a closing order. */
export const fromShot = (shot: Shot, day: string, open: Held[]): Draft | null => {
  const tickers = [...new Set(shot.tickers)]
  const symbol = tickers.length === 1 ? tickers[0] : ''
  const { combo } = shot
  let legs: (Pick<ShotLeg, 'right' | 'side' | 'strike'> & Partial<ShotLeg>)[] = combo
    ? STRATEGIES[combo.id].legs.map(([right, side], i) => ({ right, side, strike: combo.strikes[i] })) : shot.legs
  if (!legs.length) return null
  const closing = open.some((p) => p.symbol === symbol && p.expiration === shot.expiration
    && legs.every((l) => p.legs.some((h) => h.right === l.right && h.strike === l.strike && Math.sign(h.quantity) === -l.side)))
  if (closing) legs = flip(legs)
  const single = legs.length === 1 && legs[0].side === -1 ? { id: legs[0].right === 'P' ? 'short_put' : 'short_call', legs } : undefined
  const found: { id: string; legs: typeof legs } | undefined = single ?? recognise(legs)
  if (!found) return null
  const base = { strategy: found.id as StrategyId, closing }
  const priced = found.legs.every((l) => l.price !== undefined)
  // Prices of the legs also show the sign. A limit price alone gets the usual sign of the strategy.
  const sum = priced ? found.legs.reduce((all, l) => all - l.side * l.price!, 0) * (closing ? -1 : 1) : undefined
  const price = shot.limit !== undefined ? Math.abs(shot.limit) * ((sum ?? (receives(base) ? 1 : -1)) >= 0 ? 1 : -1) : sum
  return {
    ...base, symbol, expiration: shot.expiration ?? '', traded_on: day, contracts: shot.contracts ?? found.legs[0].contracts,
    price: price === undefined ? undefined : cents(price), strikes: found.legs.map((l) => l.strike), prices: found.legs.map((l) => l.price),
  }
}
