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
const SMALL = new Set('a an the and or but nor of to in on at by for from with as per vs into over than it its any is are if'.split(' '))
/** Title case for headings and table labels: "Is it a good business" becomes "Is it a Good Business". */
export const titleCase = (text: string) => {
  let start = true
  return text.split(/(\s+)/).map((word) => {
    if (!word.trim()) return word
    const first = start
    start = /[:?.]$/.test(word)
    return word.split('-').map((part, i) =>
      /[A-Z]/.test(part) || (SMALL.has(part.replace(/[^a-z]/g, '')) && !(first && i === 0)) ? part
        : part.replace(/^([^a-z0-9]*)([a-z])/, (_, before: string, letter: string) => before + letter.toUpperCase())).join('-')
  }).join('')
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
