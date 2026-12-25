import assert from 'node:assert/strict'
import { test } from 'node:test'
import { evaluate, fill, greeks, impliedVol, largest, optionDelta, optionValue, recognise, startStrikes, STRATEGIES } from '../src/trade.ts'

const near = (a, b, by = 1e-6) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`)
const T = 30 / 365
const trade = (id, strikes, vols, more = {}) => {
  const legs = STRATEGIES[id].legs.map(([right, side], i) => ({ right, side, strike: strikes[i], price: optionValue(right, 100, strikes[i], T, vols[i] ?? vols[0]) }))
  return evaluate({ legs, spot: 100, days: 30, iv: 0.3, expected: 0.3, fee: 0, ...more })
}

test('prices match the server, which computed these numbers', () => {
  near(optionValue('C', 100, 105, T, 0.3), 1.661974910067812, 1e-6)
  near(optionValue('P', 100, 95, T, 0.3), 1.3332010657071685, 1e-6)
  near(optionDelta('P', 100, 95, T, 0.3), -0.24900887149337592, 1e-6)
  near(impliedVol('P', 1.3332010657071685, 100, 95, T), 0.3)
})

test('a bull put spread has the textbook numbers', () => {
  const legs = [{ right: 'P', side: 1, strike: 90, price: 0.5 }, { right: 'P', side: -1, strike: 95, price: 1.5 }]
  const r = evaluate({ legs, spot: 100, days: 30, iv: 0.3, expected: 0.3, fee: 0.65 })
  near(r.net, 100); near(r.fees, 2.6); near(r.maxProfit, 97.4); near(r.maxLoss, 402.6); near(r.breakEvens[0], 94.026)
  near(r.needed, 402.6 / 500); near(r.at(80), -402.6); near(r.at(120), 97.4)
  assert.ok(r.chance > r.chanceMaxProfit && r.chanceMaxLoss < 0.2)
})

test('fairly priced options are worth nothing, before and after skew', () => {
  for (const [id, strikes] of Object.entries({ bull_put: [90, 95], bear_call: [105, 110], iron_condor: [90, 95, 105, 110], iron_butterfly: [92, 100, 100, 108], call_debit: [100, 105], put_debit: [95, 100], long_call: [100], long_put: [100] })) {
    near(trade(id, strikes, [0.3]).value, 0, 1e-4)
    near(trade(id, strikes, [0.36, 0.33, 0.28, 0.27]).value, 0, 1e-4)
  }
})

test('sellers gain when the symbol moves less than implied, and buyers when it moves more', () => {
  assert.ok(trade('iron_condor', [90, 95, 105, 110], [0.3], { expected: 0.2 }).value > 0)
  assert.ok(trade('iron_condor', [90, 95, 105, 110], [0.3], { expected: 0.4 }).value < 0)
  assert.ok(trade('long_call', [100], [0.3], { expected: 0.4 }).value > 0)
  near(trade('bull_put', [90, 95], [0.3], { fee: 0.65 }).value, -2.6, 1e-4)
})

test('chances agree with a simulation of a million prices', () => {
  let seed = 7
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647
  const r = trade('iron_condor', [90, 95, 105, 110], [0.3])
  let [won, best, worst] = [0, 0, 0]
  const N = 1_000_000
  for (let i = 0; i < N; i++) {
    const z = Math.sqrt(-2 * Math.log(random())) * Math.cos(2 * Math.PI * random())
    const result = r.at(100 * Math.exp((0.04 - 0.045) * T + 0.3 * Math.sqrt(T) * z))
    won += result > 0; best += result > r.maxProfit - 1e-6; worst += result < -r.maxLoss + 1e-6
  }
  near(r.chance, won / N, 0.003); near(r.chanceMaxProfit, best / N, 0.003); near(r.chanceMaxLoss, worst / N, 0.003)
  assert.equal(r.breakEvens.length, 2)
})

test('a long call can earn without limit', () => {
  const r = trade('long_call', [100], [0.3])
  assert.equal(r.maxProfit, Infinity)
  near(r.breakEvens[0], 100 + r.maxLoss / 100)
  assert.ok(r.chance > 0.3 && r.chance < 0.5 && r.chanceMaxProfit === 0 && r.chanceMaxLoss > 0.4)
})

test('impossible trades are explained instead of calculated', () => {
  assert.match(trade('bull_put', [95, 90], [0.3]), /strikes must rise/)
  assert.match(trade('bull_put', [95, 95], [0.3]), /strikes must rise/)
  const legs = [{ right: 'P', side: 1, strike: 90, price: 0.5 }, { right: 'P', side: -1, strike: 95, price: 6 }]
  assert.match(evaluate({ legs, spot: 100, days: 30, iv: 0.3, expected: 0.3, fee: 0 }), /loss impossible/)
  assert.match(evaluate({ legs, spot: 100, days: 0, iv: 0.3, expected: 0.3, fee: 0 }), /expiration/)
})

test('the size respects the limit of one trade and of all trades together', () => {
  const account = { size: 20000, atRisk: 0, perTrade: 2, total: 50 }
  assert.deepEqual([largest(account, 100).contracts, largest(account, 401).contracts], [4, 0])
  const full = largest({ ...account, atRisk: 9800 }, 100)
  assert.deepEqual([full.contracts, full.limit], [2, 'total'])
  assert.equal(largest({ ...account, atRisk: 12000 }, 100).contracts, 0)
})

test('every strategy starts from strikes that make a valid trade', () => {
  const quotes = ['C', 'P'].flatMap((right) => Array.from({ length: 41 }, (_, i) => 80 + i).map((strike) => {
    const value = optionValue(right, 100, strike, T, 0.3)
    return [right, strike, value * 0.98, value * 1.02, 0.3]
  }))
  for (const id of Object.keys(STRATEGIES)) {
    const strikes = startStrikes(id, quotes, 100, T)
    const legs = STRATEGIES[id].legs.map(([right, side], i) => ({ right, side, strike: strikes[i], price: fill(quotes.find((q) => q[0] === right && q[1] === strikes[i]), side) }))
    assert.equal(typeof evaluate({ legs, spot: 100, days: 30, iv: 0.3, expected: 0.3, fee: 0.65 }), 'object', id)
  }
  assert.deepEqual(startStrikes('bull_put', [], 100, T), [undefined, undefined])
})

test('Greeks match the server', () => {
  const found = greeks('P', 100, 95, T, 0.3)
  for (const [name, value] of Object.entries({"delta": -0.24900887149337592, "gamma": 0.036869710001367705, "theta": -0.04258083827948952, "vega": 0.09091161370200256})) near(found[name], value, 1e-6)
})

test('a worse price than the fair one costs money when the volatility of the leg is known', () => {
  const [low, high] = [90, 95].map((strike) => optionValue('P', 100, strike, T, 0.3))
  const legs = [{ right: 'P', side: 1, strike: 90, price: low + 0.05, vol: 0.3 }, { right: 'P', side: -1, strike: 95, price: high - 0.05, vol: 0.3 }]
  near(evaluate({ legs, spot: 100, days: 30, iv: 0.3, expected: 0.3, fee: 0 }).value, -10, 1e-4)
})

test('free cash also limits the size', () => {
  const account = { size: 20000, atRisk: 0, perTrade: 2, total: 50 }
  assert.deepEqual([largest({ ...account, cash: 250 }, 100).contracts, largest({ ...account, cash: 250 }, 100).limit], [2, 'cash'])
  assert.equal(largest({ ...account, cash: 0 }, 100).contracts, 0)
})

test('legs from a screenshot are recognised in any order', () => {
  const leg = (right, side, strike) => ({ right, side, strike })
  const found = recognise([leg('P', -1, 335), leg('P', 1, 325)])
  assert.deepEqual([found.id, found.legs.map((l) => l.strike)], ['bull_put', [325, 335]])
  assert.equal(recognise([leg('C', 1, 110), leg('C', -1, 105), leg('P', -1, 95), leg('P', 1, 90)]).id, 'iron_condor')
  assert.equal(recognise([leg('C', 1, 110), leg('C', -1, 100), leg('P', -1, 100), leg('P', 1, 90)]).id, 'iron_butterfly')
  assert.equal(recognise([leg('C', -1, 100)]), undefined)
})
