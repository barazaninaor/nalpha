import assert from 'node:assert/strict'
import { test } from 'node:test'
import { firstEntry, listsOf, nowText, oldStars, statusText, triggerText } from '../src/watch.ts'

const item = (changes) => ({ symbol: 'SPY', note: '', trigger: null, added_on: '2026-12-28', now: null, met: null, ...changes })

test('stars from the browser are read, and broken ones do no harm', () => {
  assert.deepEqual(oldStars('["SPY","BRK.B"]'), ['SPY', 'BRK.B'])
  for (const broken of [null, '', '{', '{"a":1}', '[1,null,"spy;"]']) assert.deepEqual(oldStars(broken), [])
})

test('a trigger and its state are told in words', () => {
  const trigger = { metric: 'iv_rank', side: 'above', value: 50 }
  assert.equal(triggerText(trigger), 'IV Rank 50 or more')
  assert.equal(triggerText({ metric: 'price', side: 'below', value: 99.5 }), 'Price 99.50 or less')
  assert.equal(statusText(item({ trigger, now: 55, met: true })), 'Reached')
  assert.equal(statusText(item({ trigger, now: 40, met: false })), 'Waiting')
  assert.equal(statusText(item({ trigger })), 'No data')
  assert.equal(nowText(item({ trigger, now: 0, met: false })), '0')
  assert.equal(statusText(item({})), '–')
})

test('only the IV Rank list starts with a number to wait for', () => {
  assert.equal(triggerText(firstEntry('wait-iv-rank').trigger), 'IV Rank 50 or more')
  assert.deepEqual(firstEntry('stars'), {})
})

test('the lists of a symbol are found', () => {
  const lists = [{ id: 'a', name: 'A', items: [item({})] }, { id: 'b', name: 'B', items: [] }]
  assert.deepEqual(listsOf(lists, 'SPY').map((l) => l.id), ['a'])
})
