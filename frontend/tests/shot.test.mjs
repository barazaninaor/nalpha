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
  assert.deepEqual(shot.legs, [{ right: 'P', side: -1, strike: 335, price: 4.92 }, { right: 'P', side: 1, strike: 325, price: 3.07 }])
  assert.equal(shot.expiration, '2027-01-29')
  assert.deepEqual(readShot(lines('AAPL 20270129 335.5 C  -2  4.10')).legs, [{ right: 'C', side: -1, strike: 335.5, price: 4.1 }])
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
  assert.deepEqual(readShot(lines('hello world 12 34')), { quotes: [], legs: [], expiration: undefined, account: { size: undefined, cash: undefined } })
  assert.deepEqual(['1,234.50', '−0.3O', '.45', '23%', 'abc', '1.2.3', '-'].map(toNumber), [1234.5, -0.3, 0.45, 23, undefined, undefined, undefined])
})
