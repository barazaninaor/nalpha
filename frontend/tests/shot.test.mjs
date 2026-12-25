import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readShot, toNumber } from '../src/shot.ts'

/** Every word sits at the position of its first letter, like in a fixed-width text. */
const lines = (text) => text.split('\n').filter((l) => l.trim()).map((line) =>
  [...line.matchAll(/\S+/g)].map((m) => ({ text: m[0], x0: m.index * 10, x1: (m.index + m[0].length) * 10 })))

test('a chain with calls on the left and puts on the right', () => {
  const { quotes, legs } = readShot(lines(`
        CALLS                                      PUTS
 Bid     Ask     Delta   Volume  Strike   Bid     Ask     Delta    Theta
 12.10   12.40   0.612   1,204   335      4.70    5.60    -0.301   -0.12
 8.30    8.50    0.498           345      8.10    8.35    -0.502   -0.13`))
  assert.deepEqual(quotes[0], { right: 'C', strike: 335, bid: 12.1, ask: 12.4, delta: 0.612 })
  assert.deepEqual(quotes[1], { right: 'P', strike: 335, bid: 4.7, ask: 5.6, delta: -0.301, theta: -0.12 })
  assert.deepEqual([quotes.length, quotes[3].strike, legs], [4, 345, []])
})

test('a list of puts only, and quotes that cannot be right', () => {
  const { quotes } = readShot(lines(`
 PUTS  JAN 29 '27
 Strike   Bid Size  Bid    Ask    IV      Delta
 335      12        4.70   5.60   23.1%   -.301
 340      9         7.70   6.10   22.9%   -34`))
  assert.deepEqual(quotes, [{ right: 'P', strike: 335, bid: 4.7, ask: 5.6, iv: 23.1, delta: -0.301 }, { right: 'P', strike: 340, iv: 22.9 }])
})

test('lost decimal points and minus signs are put back, and a column without a header is left out', () => {
  const at = (text, x) => ({ text, x0: x, x1: x + 60 })
  const row = (...pairs) => pairs.map(([text, x]) => at(text, x))
  const { quotes } = readShot([
    row(['CALLS', 366]),
    row(['Bid', 67], ['Ask', 260], ['Strike', 906], ['Bid', 1147], ['Ask', 1340], ['Delta', 1537], ['Theta', 1745]),
    row(['7.70', 66], ['855', 263], ['330', 906], ['455', 1146], ['590', 1343], ['0241', 1536], ['0.114', 1746], ['250%', 1956]),
  ])
  assert.deepEqual(quotes, [{ right: 'C', strike: 330, bid: 7.7, ask: 8.55 }, { right: 'P', strike: 330, bid: 4.55, ask: 5.9, delta: -0.241, theta: -0.114 }])
})

test('the legs of an order or a position, with its expiration', () => {
  const shot = readShot(lines(`
 SELL 1 AAPL Jan29'27 335 PUT @ 4.92
 BUY 1 AAPL Jan29'27 325 PUT LMT 3.07`))
  assert.deepEqual(shot.legs, [{ right: 'P', side: -1, strike: 335, price: 4.92, contracts: 1 }, { right: 'P', side: 1, strike: 325, price: 3.07, contracts: 1 }])
  assert.deepEqual([shot.tickers, shot.contracts, shot.limit], [['AAPL', 'AAPL'], 1, undefined])
  assert.equal(shot.expiration, '2027-01-29')
  assert.deepEqual(readShot(lines('AAPL 20270129 335.5 C  -2  4.10')).legs, [{ right: 'C', side: -1, strike: 335.5, price: 4.1, contracts: 2 }])
  assert.equal(readShot(lines('29 JAN 27  something')).expiration, '2027-01-29')
})

test('account totals', () => {
  assert.deepEqual(readShot(lines(`
 Net Liquidation Value   25,431.20 USD
 Total Cash Value        18,002.10 USD
 Available Funds         12,000.00`)).account, { size: 25431.2, cash: 12000 })
  assert.deepEqual(readShot(lines('Net Liq  9,850\nCash  4,000')).account, { size: 9850, cash: 4000 })
})

test('other pictures give nothing', () => {
  const { combo, contracts, limit, tickers, ...rest } = readShot(lines('hello world 12 34'))
  assert.deepEqual([combo, contracts, limit, tickers], [undefined, undefined, undefined, []])
  assert.deepEqual(rest, { quotes: [], legs: [], expiration: undefined, account: { size: undefined, cash: undefined } })
  assert.deepEqual(['1,234.50', '−0.3O', '.45', '23%', 'abc', '1.2.3', '-'].map(toNumber), [1234.5, -0.3, 0.45, 23, undefined, undefined, undefined])
})

test('a whole strategy on one line, with contracts, limit and date', () => {
  const read = (text) => { const s = readShot(lines(text)); return [s.combo?.id, s.combo?.strikes, s.contracts, s.limit, s.expiration, s.tickers] }
  assert.deepEqual(read("BUY 2 NFLX Jan29'27 57.5/62 Bull Put Spread LMT -1.35"), ['bull_put', [57.5, 62], 2, 1.35, '2027-01-29', ['NFLX']])
  assert.deepEqual(read("SELL 3 NFLX Jan2927 70/75 Call Vertical @ 110"), ['bear_call', [70, 75], 3, 1.1, '2027-01-29', ['NFLX']])
  assert.deepEqual(read("BUY 1 NFLX Jan29'27 70/75 Call Vertical\nLimit Price 2.05"), ['call_debit', [70, 75], 1, 2.05, '2027-01-29', ['NFLX']])
  assert.deepEqual(read("BUY 1 NFLX Jan29'27 62/57.5 Bear Put Spread"), ['put_debit', [57.5, 62], 1, undefined, '2027-01-29', ['NFLX']])
  assert.deepEqual(read("SELL 1 NFLX Jan29'27 55/60/70/75 Iron Condor 1.80").slice(0, 4), ['iron_condor', [55, 60, 70, 75], 1, 1.8])
  assert.deepEqual(read("SELL 1 NFLX Jan29'27 55/65/75 Iron Butterfly 4.80").slice(0, 2), ['iron_butterfly', [55, 65, 65, 75]])
  assert.equal(read('NFLX 70/75 Call')[0], undefined) // no side and no name
  assert.equal(read('12/25/2026 Put')[0], undefined)
})

test('legs with a date without a year, different contracts, and a net price on its own line', () => {
  const shot = readShot(lines(`
 Sell 2 NFLX Jan 29 62 Put
 Buy 2 NFLX Jan 29 57.5 Put
 Net Credit 1.35`))
  assert.match(shot.expiration, /^20\d\d-01-29$/)
  assert.deepEqual([shot.legs.map((l) => [l.side, l.strike]), shot.contracts, shot.limit], [[[-1, 62], [1, 57.5]], 2, 1.35])
  assert.equal(readShot(lines('Buy 1 F Jan 29 28 Put')).legs[0].strike, 28)
  assert.equal(readShot(lines('SELL 2 F JAN 29 12 PUT\nBUY 1 F JAN 29 10 PUT')).contracts, undefined)
})

test('Greeks in a table of legs belong to their legs', () => {
  const at = (text, x) => ({ text, x0: x, x1: x + 40 })
  const row = (first, ...rest) => [...first.split(' ').map((w, i) => at(w, i * 45)), ...rest.map(([w, x]) => at(w, x))]
  const { legs } = readShot([
    [at('Contract', 0), at('Price', 330), at('IV', 420), at('Delta', 510), at('Gamma', 600), at('Theta', 690), at('Vega', 780)],
    row("SELL 2 NFLX Jan29'27 62 PUT", ['1.92', 330], ['38.1%', 420], ['0.312', 510], ['0.045', 600], ['0.041', 690], ['0.071', 780]),
    row("BUY 2 NFLX Jan29'27 57 PUT", ['0.77', 330], ['40.2%', 420], ['-0142', 510], ['0.028', 600], ['-0.029', 690], ['0.045', 780]),
  ])
  assert.deepEqual(legs, [
    { right: 'P', side: -1, strike: 62, price: 1.92, contracts: 2, iv: 38.1, delta: -0.312, gamma: 0.045, theta: -0.041, vega: 0.071 },
    { right: 'P', side: 1, strike: 57, price: 0.77, contracts: 2, iv: 40.2, delta: -0.142, gamma: 0.028, theta: -0.029, vega: 0.045 }])
})
