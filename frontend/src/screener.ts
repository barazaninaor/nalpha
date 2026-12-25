import { useEffect, useState } from 'react'
import type { ScreenerRow } from './types'

/** Remembered in this browser only. */
export const useStored = <T,>(key: string, first: T) => {
  const [value, setValue] = useState<T>(() => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? '') as T
    } catch {
      return first
    }
  })
  useEffect(() => localStorage.setItem(key, JSON.stringify(value)), [key, value])
  return [value, setValue] as const
}

export const today = () => new Date().toLocaleDateString('en-CA')
export const daysTo = (day: string | null) =>
  day ? Math.round((Date.parse(day) - Date.parse(today())) / 86_400_000) : null

export type Lean = 'bullish' | 'bearish' | 'neutral'
/** What most technical rules say. It describes the chart. It did not forecast direction in the backtests. */
export const lean = ({ techs }: ScreenerRow): Lean | null => {
  if (!techs) return null
  const [up, flat, down] = techs
  const edge = (up - down) / Math.max(up + flat + down, 1)
  return edge > 0.2 ? 'bullish' : edge < -0.2 ? 'bearish' : 'neutral'
}

const SELL: Record<Lean, string> = {
  bullish: 'bull put spread', bearish: 'bear call spread', neutral: 'iron condor, or an iron butterfly when IV Rank is above 70',
}
const BUY: Record<Lean, string> = { bullish: 'call debit spread', bearish: 'put debit spread', neutral: 'calendar spread' }
/** The structure the course matches with IV Rank and direction. Only ones with a limited loss. */
export const structure = (row: ScreenerRow) => {
  const side = lean(row)
  if (row.iv_rank === null || !side) return null
  return (row.iv_rank >= 50 ? SELL : BUY)[side]
}

export const EVENT_DAYS = 45
export const clearOf = (day: string | null, days = EVENT_DAYS) => {
  const left = daysTo(day)
  return left === null || left > days
}
/** Passes the steps of the entry checklist that data can answer. */
export const isIdea = (row: ScreenerRow) =>
  (row.liquidity ?? 0) >= 3 && (row.iv_rank ?? 0) >= 50 && clearOf(row.earnings)
