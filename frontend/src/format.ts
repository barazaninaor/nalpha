import type { Validation } from './types'

export const money = (value: number, digits = 0) =>
  value.toLocaleString('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: digits, maximumFractionDigits: digits })
export const signedMoney = (value: number) => (value > 0 ? '+' : '') + money(value)
export const percent = (value: number, digits = 1) => `${value.toFixed(digits)}%`
export const signedPercent = (value: number, digits = 1) => (value > 0 ? '+' : '') + percent(value, digits)
export const label = (value: string) => {
  const text = value.replaceAll('_', ' ').replace(/\biv rank\b/i, 'IV Rank').replace(/\biv\b/i, 'IV').replace(/\bus\b/i, 'US')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
/** Names of agents: every word starts with a capital letter. */
export const agentName = (value: string) => value.split('_').map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')
export const tone = (value: number) => (value > 0 ? 'up' : value < 0 ? 'down' : '')
export const shortDate = (value: string) =>
  new Date(`${value.slice(0, 10)}T12:00:00`).toLocaleDateString('en-US', { day: 'numeric', month: 'short', year: '2-digit' })
export const dateTime = (value: string) =>
  new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
/** Sorts verdicts from worst to best. */
export const verdictRank = (data: Validation) => ['rejected', 'unproven', 'supported'].indexOf(data.verdict)
