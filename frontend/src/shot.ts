/** Finds option quotes, trade legs and account totals in the words that were read from a screenshot.
 *  No imports, so the tests can load it directly. */
export type Word = { text: string; x0: number; x1: number }
export type ShotQuote = {
  right: 'C' | 'P' | null; strike: number
  bid?: number; ask?: number; iv?: number; delta?: number; gamma?: number; theta?: number; vega?: number
}
export type ShotLeg = { right: 'C' | 'P'; side: 1 | -1; strike: number; price?: number }
export type Shot = { quotes: ShotQuote[]; legs: ShotLeg[]; expiration?: string; account: { size?: number; cash?: number } }

type Name = Exclude<keyof ShotQuote, 'right'>
const NAMES: [RegExp, Name][] = [
  [/^strikes?$/, 'strike'], [/^bid$/, 'bid'], [/^ask$/, 'ask'], [/^(iv|imp|impl|implied|impvol|ivol)$/, 'iv'],
  [/^delta$/, 'delta'], [/^gamma$/, 'gamma'], [/^theta$/, 'theta'], [/^vega$/, 'vega'],
]
const SIGNED: Name[] = ['delta', 'theta']

export const toNumber = (text: string) => {
  const tidy = text.replace(/[−–—~]/g, '-').replace(/(?<=[\d.,-])[oO]|[oO](?=[.,\d])/g, '0').replace(/[$%|[\](){}']/g, '').replace(/,(?=\d{3}(\D|$))/g, '')
  return /^[+-]?(\d+\.?\d*|\.\d+)$/.test(tidy) ? Number(tidy) : undefined
}
/** The reader sometimes loses the decimal point: 3.30 becomes 330 and 0.241 becomes 0241. Prices have two decimals. */
const pointPrice = (text: string) => {
  const value = toNumber(text)
  return value !== undefined && /^\D*\d{3,}\D*$/.test(text) ? value / 100 : value
}
const pointGreek = (text: string) => toNumber(text.replace(/^(\D*)0(\d+)$/, '$10.$2'))
const pointIv = (text: string) => {
  const value = toNumber(text)
  return value !== undefined && /^\D*\d{3,}\D*$/.test(text) ? value / 10 : value
}
const middle = (word: Word) => (word.x0 + word.x1) / 2

const chain = (lines: Word[][]): ShotQuote[] => {
  const named = (line: Word[]) => line.flatMap((word, i) => {
    const name = NAMES.find(([pattern]) => pattern.test(word.text.toLowerCase().replace(/[^a-z]/g, '')))?.[1]
    return name && !/^size/i.test(line[i + 1]?.text ?? '') ? [{ name, x: middle(word) }] : []
  })
  const top = lines.findIndex((line) => {
    const names = named(line)
    return names.length >= 3 && names.filter((c) => c.name === 'strike').length === 1
  })
  if (top < 0) return []
  const columns = named(lines[top])
  // Columns without a known name, such as Volume, also take their numbers, so these do not slide into a known one.
  const all = lines[top].map(middle)
  const nameAt = new Map(columns.map((c) => [c.x, c.name]))
  const gap = (x: number) => Math.min(...all.filter((other) => other !== x).map((other) => Math.abs(other - x)))
  const strikeAt = columns.find((c) => c.name === 'strike')!.x
  const [left, right] = [columns.filter((c) => c.x < strikeAt), columns.filter((c) => c.x > strikeAt)]
  const both = left.some((c) => right.some((other) => other.name === c.name))
  const words = lines.flat()
  const [calls, puts] = [/^calls?$/i, /^puts?$/i].map((pattern) => words.find((w) => pattern.test(w.text)))
  const swapped = calls !== undefined && puts !== undefined && puts.x0 < calls.x0
  const only = calls && !puts ? 'C' : puts && !calls ? 'P' : null
  const parts = both ? [{ side: swapped ? 'P' : 'C', columns: left }, { side: swapped ? 'C' : 'P', columns: right }] as const
    : [{ side: only, columns: [...left, ...right] }] as const

  return lines.slice(top + 1).flatMap((line) => {
    const taken = new Map<number, { value: number; far: number }>()
    for (const word of line) {
      const at = all.reduce((best, x) => (Math.abs(x - middle(word)) < Math.abs(best - middle(word)) ? x : best), Infinity)
      const far = Math.abs(at - middle(word))
      const name = nameAt.get(at)
      const read = name === 'bid' || name === 'ask' ? pointPrice : name === 'iv' ? pointIv : name && name !== 'strike' ? pointGreek : toNumber
      const value = read(word.text)
      // A number far from every header belongs to a column whose header was not read.
      if (value === undefined || far > 0.6 * gap(at)) continue
      if (far < (taken.get(at)?.far ?? Infinity)) taken.set(at, { value, far })
    }
    const strike = taken.get(strikeAt)?.value
    if (!strike || strike <= 0) return []
    return parts.flatMap(({ side, columns: own }) => {
      const quote: ShotQuote = { right: side, strike }
      for (const { name, x } of own) {
        const value = taken.get(x)?.value
        if (value !== undefined && (value >= 0 || SIGNED.includes(name))) quote[name] = value
      }
      if (quote.delta !== undefined && Math.abs(quote.delta) > 1) delete quote.delta
      // A minus sign is also easy to lose, and these signs are known.
      if (quote.delta && side) quote.delta = Math.abs(quote.delta) * (side === 'P' ? -1 : 1)
      if (quote.theta) quote.theta = -Math.abs(quote.theta)
      if (quote.bid !== undefined && quote.ask !== undefined && quote.bid > quote.ask) {
        delete quote.bid
        delete quote.ask
      }
      return Object.keys(quote).length > 2 ? [quote] : []
    })
  })
}

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
const DATES: [RegExp, (m: RegExpExecArray) => [string, string, string]][] = [
  [/\b(20\d\d)-?([01]\d)-?([0-3]\d)\b/, (m) => [m[1], m[2], m[3]]],
  [/\b([a-z]{3})[a-z]*\.?\s?(\d{1,2})\s?,?\s?['’`‘]?\s?((?:20)?\d\d)\b/i, (m) => [m[3], m[1], m[2]]],
  [/\b(\d{1,2})\s?([a-z]{3})[a-z]*\.?\s?['’`‘]?\s?((?:20)?\d\d)\b/i, (m) => [m[3], m[2], m[1]]],
]
const findDate = (text: string) => {
  for (const [pattern, order] of DATES) {
    const match = pattern.exec(text)
    if (!match) continue
    const [year, month, day] = order(match)
    const number = /\d/.test(month) ? Number(month) : MONTHS.indexOf(month.toLowerCase()) + 1
    if (number >= 1 && number <= 12 && Number(day) >= 1 && Number(day) <= 31)
      return { day: `${year.length === 2 ? '20' : ''}${year}-${String(number).padStart(2, '0')}-${day.padStart(2, '0')}`, text: match[0] }
  }
}

const findLeg = (line: string): ShotLeg | undefined => {
  const rest = line.replace(findDate(line)?.text ?? '\0', ' ')
  const option = /(\d[\d,]*(?:\.\d+)?)\s*(call|put|c|p)\b/i.exec(rest)
  const strike = option && toNumber(option[1])
  if (!option || !strike) return
  const sold = /\b(sell|sold|sld|short)\b|(^|\s)[-−–]\d+\b/i.test(rest)
  if (!sold && !/\b(buy|bot|bought|long)\b|(^|\s)\+\d+\b/i.test(rest)) return
  const after = rest.slice(option.index + option[0].length)
  const price = /(?:@|lmt|limit)\s*\$?(\d*\.?\d+)/i.exec(after)?.[1] ?? /(?:^|\s)\$?(\d*\.\d+)\b/.exec(after)?.[1]
  return { right: option[2][0].toUpperCase() as 'C' | 'P', side: sold ? -1 : 1, strike, price: price === undefined ? undefined : pointPrice(price) }
}

const amount = (text: string, names: RegExp[]) => {
  for (const name of names) {
    const found = new RegExp(`${name.source}[^\\d\\n]{0,25}(\\d[\\d,]*(?:\\.\\d+)?)`, 'i').exec(text)
    const value = found && toNumber(found[1])
    if (value) return value
  }
}

export const readShot = (lines: Word[][]): Shot => {
  const texts = lines.map((line) => line.map((w) => w.text).join(' '))
  const text = texts.join('\n')
  const quotes = chain(lines)
  return {
    quotes, legs: quotes.length ? [] : texts.flatMap((line) => findLeg(line) ?? []), expiration: findDate(text)?.day,
    account: {
      size: amount(text, [/net\s*liq\w*(?:\s*value)?/, /account\s*value/]),
      cash: amount(text, [/available\s*funds/, /settled\s*cash/, /total\s*cash(?:\s*(?:value|balance))?/, /\bcash(?:\s*(?:value|balance))?/]),
    },
  }
}
