/** The arithmetic of one option trade held to expiration. No imports, so the tests can load it directly. */
export type Right = 'C' | 'P'
/** `vol` is the leg's own implied volatility. Without it, the price decides. */
export type Leg = { right: Right; side: 1 | -1; strike: number; price: number; vol?: number }
type Shape = { name: string; kind: 'credit' | 'debit'; lean: 1 | 0 | -1; view: string; legs: [Right, 1 | -1][] }

/** Legs go from the lowest strike to the highest. Every loss is limited. */
export const STRATEGIES = {
  bull_put: { name: 'Bull put spread', kind: 'credit', lean: 1, view: 'Earns if the price rises, stands still or falls a little.', legs: [['P', 1], ['P', -1]] },
  bear_call: { name: 'Bear call spread', kind: 'credit', lean: -1, view: 'Earns if the price falls, stands still or rises a little.', legs: [['C', -1], ['C', 1]] },
  iron_condor: { name: 'Iron condor', kind: 'credit', lean: 0, view: 'Earns if the price stays inside a range.', legs: [['P', 1], ['P', -1], ['C', -1], ['C', 1]] },
  iron_butterfly: { name: 'Iron butterfly', kind: 'credit', lean: 0, view: 'Earns if the price ends close to the middle strike.', legs: [['P', 1], ['P', -1], ['C', -1], ['C', 1]] },
  call_debit: { name: 'Call debit spread', kind: 'debit', lean: 1, view: 'Earns if the price rises enough.', legs: [['C', 1], ['C', -1]] },
  put_debit: { name: 'Put debit spread', kind: 'debit', lean: -1, view: 'Earns if the price falls enough.', legs: [['P', -1], ['P', 1]] },
  long_call: { name: 'Long call', kind: 'debit', lean: 1, view: 'Earns if the price rises a lot.', legs: [['C', 1]] },
  long_put: { name: 'Long put', kind: 'debit', lean: -1, view: 'Earns if the price falls a lot.', legs: [['P', 1]] },
} satisfies Record<string, Shape>
export type StrategyId = keyof typeof STRATEGIES

const RATE = 0.04
const erf = (x: number) => {
  // Series for small values and a continued fraction for large ones: exact to about 1e-12.
  const z = Math.abs(x)
  if (z > 6) return Math.sign(x)
  if (z < 2.5) {
    let [term, sum] = [z, z]
    for (let n = 1; n < 80; n++) {
      term *= (-z * z) / n
      sum += term / (2 * n + 1)
    }
    return (Math.sign(x) * 2 * sum) / Math.sqrt(Math.PI)
  }
  let fraction = 0
  for (let n = 60; n > 0; n--) fraction = n / 2 / (z + fraction)
  return Math.sign(x) * (1 - Math.exp(-z * z) / (Math.sqrt(Math.PI) * (z + fraction)))
}
const cdf = (x: number) => 0.5 * (1 + erf(x / Math.SQRT2))
const d1 = (spot: number, strike: number, t: number, vol: number) =>
  (Math.log(spot / strike) + (RATE + (vol * vol) / 2) * t) / (vol * Math.sqrt(t))

export const optionValue = (right: Right, spot: number, strike: number, t: number, vol: number) => {
  const a = d1(spot, strike, t, vol)
  const b = a - vol * Math.sqrt(t)
  const later = strike * Math.exp(-RATE * t)
  return right === 'C' ? spot * cdf(a) - later * cdf(b) : later * cdf(-b) - spot * cdf(-a)
}
export const optionDelta = (right: Right, spot: number, strike: number, t: number, vol: number) =>
  cdf(d1(spot, strike, t, vol)) - (right === 'P' ? 1 : 0)
export type Greeks = { delta: number; gamma: number; theta: number; vega: number }
/** Per share. Theta is per calendar day and vega per volatility point, like in TWS. */
export const greeks = (right: Right, spot: number, strike: number, t: number, vol: number): Greeks => {
  const a = d1(spot, strike, t, vol)
  const b = a - vol * Math.sqrt(t)
  const density = Math.exp((-a * a) / 2) / Math.sqrt(2 * Math.PI)
  const carry = RATE * strike * Math.exp(-RATE * t) * (right === 'C' ? cdf(b) : -cdf(-b))
  return {
    delta: optionDelta(right, spot, strike, t, vol), gamma: density / (spot * vol * Math.sqrt(t)),
    theta: ((-spot * density * vol) / (2 * Math.sqrt(t)) - carry) / 365, vega: (spot * density * Math.sqrt(t)) / 100,
  }
}
/** Chance that the price ends below a level. */
const below = (level: number, spot: number, t: number, vol: number) =>
  level <= 0 ? 0 : cdf(vol * Math.sqrt(t) - d1(spot, level, t, vol))
/** The volatility a price implies, or null if no volatility gives that price. */
export const impliedVol = (right: Right, price: number, spot: number, strike: number, t: number) => {
  let [low, high] = [0.01, 5]
  if (!(optionValue(right, spot, strike, t, low) < price && price < optionValue(right, spot, strike, t, high))) return null
  for (let i = 0; i < 50; i++) {
    const middle = (low + high) / 2
    if (optionValue(right, spot, strike, t, middle) < price) low = middle
    else high = middle
  }
  return (low + high) / 2
}

export type Inputs = { legs: Leg[]; spot: number; days: number; iv: number; expected: number; fee: number }
export type Outcome = {
  net: number; fees: number; maxProfit: number; maxLoss: number; breakEvens: number[]
  chance: number; chanceMaxProfit: number; chanceMaxLoss: number; value: number; needed: number
  at: (price: number) => number
}

const intrinsic = (leg: Leg, price: number) => Math.max(leg.right === 'C' ? price - leg.strike : leg.strike - price, 0)

/** Everything about one contract, in dollars. `iv` and `expected` are yearly volatility, 0.25 for 25%.
 *  `expected` is how much the symbol will really move. Each strike keeps its own premium over `iv`, so far puts
 *  are not made to look safer than the market thinks. */
export const evaluate = ({ legs, spot, days, iv, expected, fee }: Inputs): Outcome | string => {
  if (!(spot > 0 && iv > 0 && expected > 0)) return 'Fill in the stock price and both volatilities.'
  if (!(days > 0)) return 'Choose an expiration after today.'
  if (legs.some((l) => !(l.strike > 0 && l.price >= 0))) return 'Fill in every strike and price.'
  for (let i = 1; i < legs.length; i++) {
    const same = legs[i].right !== legs[i - 1].right && legs[i].side === legs[i - 1].side
    if (legs[i].strike < legs[i - 1].strike || (legs[i].strike === legs[i - 1].strike && !same))
      return 'The strikes must rise from the first leg to the last.'
  }
  const t = days / 365
  const fees = 2 * fee * legs.length
  const net = -legs.reduce((sum, l) => sum + l.side * l.price, 0) * 100
  const at = (price: number) => net - fees + 100 * legs.reduce((sum, l) => sum + l.side * intrinsic(l, price), 0)
  const strikes = [...new Set(legs.map((l) => l.strike))]
  const corners = [0, ...strikes]
  const upward = legs.reduce((sum, l) => sum + (l.right === 'C' ? l.side : 0), 0)
  const results = corners.map(at)
  const maxProfit = upward > 0 ? Infinity : Math.max(...results)
  const maxLoss = -Math.min(...results)
  if (maxLoss <= 0) return 'These prices would make a loss impossible, so at least one of them is wrong.'
  if (maxProfit <= 0) return 'These prices leave no way to earn, so at least one of them is wrong or the costs are too high.'

  const vols = legs.map((l) => ((l.vol ?? impliedVol(l.right, l.price, spot, l.strike, t) ?? iv) * expected) / iv)
  const volNear = (price: number) => vols[legs.reduce((best, l, i) => Math.abs(l.strike - price) < Math.abs(legs[best].strike - price) ? i : best, 0)]
  const chanceBelow = (price: number) => (price === Infinity ? 1 : below(price, spot, t, volNear(price)))
  const between = (low: number, high: number) => Math.max(chanceBelow(high) - chanceBelow(low), 0)

  const breakEvens: number[] = []
  corners.forEach((low, i) => {
    const [a, high] = [results[i], corners[i + 1]]
    if (high === undefined) {
      if (upward > 0 && a < 0) breakEvens.push(low - a / (100 * upward))
    } else if (a * results[i + 1] < 0) breakEvens.push(low + ((high - low) * a) / (a - results[i + 1]))
  })
  const edges = [0, ...breakEvens, Infinity]
  const inside = (i: number) => (edges[i + 1] === Infinity ? edges[i] + 1 + strikes[strikes.length - 1] : (edges[i] + edges[i + 1]) / 2)
  const chance = edges.slice(0, -1).reduce((sum, low, i) => sum + (at(inside(i)) > 0 ? between(low, edges[i + 1]) : 0), 0)
  // Flat parts of the result, where it equals the maximum profit or loss.
  const flat = (goal: number) => corners.reduce((sum, low, i) => {
    const high = corners[i + 1] ?? Infinity
    const level = high === Infinity ? (upward === 0 ? results[i] : NaN) : results[i] === results[i + 1] ? results[i] : NaN
    return sum + (Math.abs(level - goal) < 1e-6 ? between(low, high) : 0)
  }, 0)
  const value = net - fees + 100 * legs.reduce((sum, l, i) => sum + l.side * optionValue(l.right, spot, l.strike, t, vols[i]), 0)
  return {
    net, fees, maxProfit, maxLoss, breakEvens, chance, value, at,
    chanceMaxProfit: flat(maxProfit), chanceMaxLoss: flat(-maxLoss),
    needed: maxProfit === Infinity ? 0 : maxLoss / (maxLoss + maxProfit),
  }
}

/** `cash` is what is free for new trades. Without it, cash is not checked. */
export type Account = { size: number; atRisk: number; perTrade: number; total: number; cash?: number }
/** The most contracts that respect every limit, and which limit decided. */
export const largest = ({ size, atRisk, perTrade, total, cash = Infinity }: Account, maxLoss: number) => {
  const trade = Math.max((size * perTrade) / 100, 0)
  const room = Math.max((size * total) / 100 - atRisk, 0)
  const least = Math.min(trade, room, cash)
  const limit = least === trade ? 'trade' as const : least === room ? 'total' as const : 'cash' as const
  return { contracts: Math.floor(Math.max(least, 0) / maxLoss + 1e-9), trade, room, limit }
}

export type Quote = [right: Right, strike: number, bid: number, ask: number, iv: number]
/** The strategy that these legs form, with the legs in its order. */
export const recognise = <T extends { right: Right; side: 1 | -1; strike: number }>(legs: T[]) => {
  const sorted = [...legs].sort((a, b) => a.strike - b.strike || (a.right === 'P' ? -1 : 1))
  const id = (Object.keys(STRATEGIES) as StrategyId[]).find((key) => {
    const shape: Shape = STRATEGIES[key]
    return shape.legs.length === sorted.length && shape.legs.every(([right, side], i) => sorted[i].right === right && sorted[i].side === side)
  })
  return id === 'iron_condor' && sorted[1].strike === sorted[2].strike ? { id: 'iron_butterfly' as const, legs: sorted } : id && { id, legs: sorted }
}

/** Halfway between the middle price and the worst one, like the simulator. */
export const fill = ([, , bid, ask]: Quote, side: 1 | -1) => Math.round((((bid + ask) / 2 + (side * (ask - bid)) / 4)) * 1000) / 1000

/** Strikes to start from: 30 delta for a short leg, and the money for a bought one. The user changes them freely. */
export const startStrikes = (id: StrategyId, quotes: Quote[], spot: number, t: number): (number | undefined)[] => {
  const of = (right: Right) => quotes.filter((q) => q[0] === right).sort((a, b) => a[1] - b[1])
  const nearest = (list: Quote[], score: (q: Quote) => number) =>
    list.reduce<Quote | undefined>((best, q) => (!best || score(q) < score(best) ? q : best), undefined)?.[1]
  const byDelta = (right: Right, delta: number) =>
    nearest(of(right), (q) => Math.abs(Math.abs(optionDelta(right, spot, q[1], t, q[4])) - delta))
  const further = (right: Right, from: number | undefined, way: 1 | -1) => from === undefined ? undefined
    : nearest(of(right).filter((q) => (q[1] - from) * way > 0), (q) => Math.abs(q[1] - (from + way * spot * 0.03)))
  const [put, call] = [byDelta('P', 0.3), byDelta('C', 0.3)]
  const callsToo = new Set(of('C').map((q) => q[1]))
  const middle = nearest(of('P').filter((q) => callsToo.has(q[1])), (q) => Math.abs(q[1] - spot))
  const [atPut, atCall] = [byDelta('P', 0.5), byDelta('C', 0.5)]
  switch (id) {
    case 'bull_put': return [further('P', put, -1), put]
    case 'bear_call': return [call, further('C', call, 1)]
    case 'iron_condor': return [further('P', put, -1), put, call, further('C', call, 1)]
    case 'iron_butterfly': return [nearest(of('P').filter((q) => middle !== undefined && q[1] < middle), (q) => Math.abs(q[1] - spot * 0.94)), middle, middle,
      nearest(of('C').filter((q) => middle !== undefined && q[1] > middle), (q) => Math.abs(q[1] - spot * 1.06))]
    case 'call_debit': return [atCall, further('C', atCall, 1)]
    case 'put_debit': return [further('P', atPut, -1), atPut]
    case 'long_call': return [atCall]
    case 'long_put': return [atPut]
  }
}
