import assert from 'node:assert/strict'
import { test } from 'node:test'
import { emptyDraft, fromShot, missing, toEntry } from '../src/journal.ts'

const DAY = '2026-12-28'
const shot = (changes) => ({ quotes: [], legs: [], tickers: ['SPY'], expiration: '2027-01-29', contracts: 2, account: {}, ...changes })
const spread = [{ right: 'P', side: -1, strike: 500, price: 3 }, { right: 'P', side: 1, strike: 490, price: 2 }]

test('a complete picture is ready to save, with the right sign', () => {
  const draft = fromShot(shot({ legs: spread }), DAY, [])
  assert.deepEqual(missing(draft, ['SPY']), [])
  const entry = toEntry(draft)
  assert.equal(entry.price, 1)
  assert.equal(entry.fees, 2.6)
  assert.deepEqual(entry.legs, [{ right: 'P', side: 1, strike: 490, price: 2 }, { right: 'P', side: -1, strike: 500, price: 3 }])
})

test('an order that reverses an open position closes it', () => {
  const open = [{ symbol: 'SPY', expiration: '2027-01-29', legs: [{ right: 'P', strike: 500, quantity: -2 }, { right: 'P', strike: 490, quantity: 2 }] }]
  const legs = spread.map((l) => ({ ...l, side: -l.side }))
  const draft = fromShot(shot({ legs }), DAY, open)
  assert.equal(draft.strategy, 'bull_put')
  assert.ok(draft.closing)
  assert.equal(draft.price, -1)
  assert.deepEqual(toEntry(draft).legs.map((l) => l.side), [-1, 1])
})

test('a combination with a limit takes the sign of its strategy', () => {
  const credit = fromShot(shot({ combo: { id: 'bull_put', strikes: [490, 500] }, limit: 1.05 }), DAY, [])
  assert.equal(credit.price, 1.05)
  assert.equal(fromShot(shot({ combo: { id: 'call_debit', strikes: [500, 510] }, limit: 4 }), DAY, []).price, -4)
})

test('single sold options are known, and missing facts are named', () => {
  const draft = fromShot(shot({ legs: [spread[0]], tickers: [], contracts: undefined }), DAY, [])
  assert.equal(draft.strategy, 'short_put')
  assert.deepEqual(missing(draft, ['SPY']), ['symbol', 'contracts'])
  assert.equal(fromShot(shot({}), DAY, []), null)
  assert.deepEqual(missing(emptyDraft(DAY), ['SPY']), ['symbol', 'expiration', 'strikes', 'price'])
})
