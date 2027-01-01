import { useCallback, useEffect, useState } from 'react'
import { request, useApi } from './api'
import type { Watchlist } from './types'
import { oldStars } from './watch'

const PATH = '/owner/watchlists'
const OLD = 'nalpha_stars'

let moving: Promise<unknown> | null = null
/** They leave the browser only after the account has them, and a copy stays under another name. */
const moveStars = async () => {
  const saved = localStorage.getItem(OLD)
  if (saved === null) return false
  const symbols = oldStars(saved)
  if (symbols.length) {
    await request(`${PATH}/stars/import`, { symbols })
    localStorage.setItem(`${OLD}_moved`, saved)
  }
  localStorage.removeItem(OLD)
  return symbols.length > 0
}

export const useWatchlists = () => {
  const { data, error: failed, reload } = useApi<Watchlist[]>(PATH)
  const [answer, setAnswer] = useState<{ after: Watchlist[] | undefined; lists: Watchlist[] }>()
  const [error, setError] = useState('')
  useEffect(() => {
    moving ??= moveStars().then((moved) => moved && reload()).catch(() => undefined).finally(() => { moving = null })
  }, [reload])
  // The answer to a change is shown until the next full load arrives.
  const lists = answer && answer.after === data ? answer.lists : data
  const change = useCallback(async (path: string, body: object = {}) => {
    try {
      const changed = await request<Watchlist[]>(`${PATH}/${path}`, body)
      setAnswer({ after: data, lists: changed })
      setError('')
      return true
    } catch (reason) {
      setError((reason as Error).message)
      return false
    }
  }, [data])
  return { lists, error: error || (lists ? '' : failed ?? ''), change, reload }
}
export type Change = ReturnType<typeof useWatchlists>['change']
