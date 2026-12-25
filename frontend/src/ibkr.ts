import { useEffect, useState } from 'react'
import { useApi } from './api'
import type { Right } from './trade'

export type IbkrAccount = {
  size: number; cash: number; free: number; at_risk: number; unlimited: string[]; positions: number; paper: boolean; at: string
}
export type IbkrState = { connected: boolean; orders: boolean; account: IbkrAccount | null }
export type IbkrLeg = { bid: number | null; ask: number | null; iv: number | null; delta?: number; gamma?: number; theta?: number; vega?: number }
type Answer = { status: 'offline' | 'waiting' | 'ready'; data: { spot: number | null; live: boolean; at: string; legs: Record<string, IbkrLeg> } | null }
export type Order = {
  id: string; created_at: string; status: string; filled: number; price: number | null; message: string | null; cancel: boolean
  symbol: string; strategy: string; expiration: string; contracts: number; limit: number; closing?: boolean; tif?: 'DAY' | 'GTC'
  legs: { right: Right; side: 1 | -1; strike: number }[]
}
export const ACTIVE = ['waiting', 'sending', 'working']

/** Loads again and again, at a pace that can depend on the newest answer. */
export const usePolled = <T,>(path: string | null, pace: (data: T | undefined) => number) => {
  const found = useApi<T>(path)
  const { data, error, reload } = found
  const wait = pace(data)
  useEffect(() => {
    if (!path || !wait) return
    const timer = setInterval(reload, wait)
    return () => clearInterval(timer)
  }, [path, wait, reload, data, error])
  return found
}

export const useIbkr = () => usePolled<IbkrState>('/ibkr', () => 20_000)
const CHANGED = 'nalpha-orders'
export const ordersChanged = () => window.dispatchEvent(new Event(CHANGED))
export const useOrders = () => {
  const found = usePolled<Order[]>('/ibkr/orders', (orders) => (orders?.some((o) => ACTIVE.includes(o.status)) ? 3000 : 30_000))
  const { reload } = found
  useEffect(() => {
    window.addEventListener(CHANGED, reload)
    return () => window.removeEventListener(CHANGED, reload)
  }, [reload])
  return found
}

/** Quotes and Greeks from TWS for these legs. TWS answers after about ten seconds. */
export const useIbkrQuotes = (connected: boolean, symbol: string, expiration: string, legs: string) => {
  const [asked, setAsked] = useState('')
  const wanted = connected && expiration && legs ? `/ibkr/${symbol}/${expiration}/${legs}` : ''
  useEffect(() => {
    const timer = setTimeout(() => setAsked(wanted), 700) // not on every key that is typed
    return () => clearTimeout(timer)
  }, [wanted])
  const { data, error } = usePolled<Answer>(asked && asked === wanted ? asked : null, (answer) => (answer?.status === 'ready' ? 60_000 : 3000))
  // While newer quotes are on their way, the last ones for the same legs stay on the page.
  const [last, setLast] = useState<{ path: string; data: Answer['data'] }>()
  if (data?.data && (last?.path !== asked || last.data !== data.data)) setLast({ path: asked, data: data.data })
  const quotes = wanted && last?.path === wanted ? last.data : null
  return { quotes, waiting: Boolean(wanted) && !quotes && !error }
}
