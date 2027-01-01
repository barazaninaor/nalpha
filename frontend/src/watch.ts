import type { Trigger, Watched, Watchlist } from './types'

export const STARS = 'stars' // the list that the star button fills
/** What a new symbol starts with. The course sells premium from IV Rank 50. */
export const firstEntry = (list: string): { trigger?: Trigger } =>
  list === 'wait-iv-rank' ? { trigger: { metric: 'iv_rank', side: 'above', value: 50 } } : {}
export const METRICS: Record<Trigger['metric'], string> = { iv_rank: 'IV Rank', price: 'Price', rsi: 'RSI' }

export const number = (metric: Trigger['metric'], value: number) => metric === 'price' ? value.toFixed(2) : String(value)
export const triggerText = (t: Trigger | null) =>
  t ? `${METRICS[t.metric]} ${number(t.metric, t.value)} or ${t.side === 'above' ? 'more' : 'less'}` : '–'
export const nowText = (w: Watched) => w.trigger && w.now !== null ? number(w.trigger.metric, w.now) : '–'
export const statusText = (w: Watched) => !w.trigger ? '–' : w.met === null ? 'No data' : w.met ? 'Reached' : 'Waiting'
export const listsOf = (lists: Watchlist[], symbol: string) => lists.filter((l) => l.items.some((i) => i.symbol === symbol))

/** Stars that an older version of the site kept in the browser. */
export const oldStars = (saved: string | null): string[] => {
  try {
    const found: unknown = JSON.parse(saved ?? '[]')
    return Array.isArray(found) ? found.filter((s): s is string => typeof s === 'string' && /^[A-Z][A-Z0-9.-]{0,11}$/.test(s)) : []
  } catch {
    return []
  }
}
