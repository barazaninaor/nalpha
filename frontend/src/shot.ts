/** Finds option quotes, trade legs and account totals in the words that were read from a screenshot.
 *  No imports, so the tests can load it directly. */
export type Word = { text: string; x0: number; x1: number }
export type ShotQuote = {
  right: 'C' | 'P' | null; strike: number
  bid?: number; ask?: number; iv?: number; delta?: number; gamma?: number; theta?: number; vega?: number
}
export type ShotGreeks = { iv?: number; delta?: number; gamma?: number; theta?: number; vega?: number }
export type ShotLeg = { right: 'C' | 'P'; side: 1 | -1; strike: number; price?: number; contracts?: number } & ShotGreeks
/** A strategy on one line, such as "325/335 Bull Put Spread". The strikes go up. */
export type ShotCombo = { id: 'bull_put' | 'bear_call' | 'call_debit' | 'put_debit' | 'iron_condor' | 'iron_butterfly'; strikes: number[] }
export type Shot = {
  quotes: ShotQuote[]; legs: ShotLeg[]; combo?: ShotCombo; expiration?: string; tickers: string[]
  contracts?: number; limit?: number; account: { size?: number; cash?: number }
}

type Name = Exclude<keyof ShotQuote, 'right'>
const NAMES: [RegExp, Name][] = [
  [/^strikes?$/, 'strike'], [/^bid$/, 'bid'], [/^ask$/, 'ask'], [/^(iv|imp|impl|implied|impvol|ivol)$/, 'iv'],
  [/^delta$/, 'delta'], [/^gamma$/, 'gamma'], [/^theta$/, 'theta'], [/^vega$/, 'vega'],
]
const SIGNED: Name[] = ['delta', 'theta']
const GREEKS: Name[] = ['iv', 'delta', 'gamma', 'theta', 'vega']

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

/** The words of a header row that name a known column. */
const named = (line: Word[]) => line.flatMap((word, i) => {
  const name = NAMES.find(([pattern]) => pattern.test(word.text.toLowerCase().replace(/[^a-z]/g, '')))?.[1]
  return name && !/^size/i.test(line[i + 1]?.text ?? '') ? [{ name, x: middle(word) }] : []
})

/** Reads the numbers of a row by the header above them. `all` also has the columns without a known name,
 *  such as Volume, so their numbers do not slide into a known one. */
const underHeader = (line: Word[], columns: { name: Name; x: number }[], all: number[]) => {
  const nameAt = new Map(columns.map((c) => [c.x, c.name]))
  const gap = (x: number) => Math.min(...all.filter((other) => other !== x).map((other) => Math.abs(other - x)))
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
  return taken
}
/** A minus sign is easy to lose, and these signs are known. A delta above 1 belongs to a whole position. */
const tidyGreeks = <T extends ShotGreeks>(found: T, side: 'C' | 'P' | null) => {
  if (found.delta !== undefined && Math.abs(found.delta) > 1) delete found.delta
  if (found.delta && side) found.delta = Math.abs(found.delta) * (side === 'P' ? -1 : 1)
  if (found.theta) found.theta = -Math.abs(found.theta)
  return found
}

const chain = (lines: Word[][]): ShotQuote[] => {
  const top = lines.findIndex((line) => {
    const names = named(line)
    return names.length >= 3 && names.filter((c) => c.name === 'strike').length === 1
  })
  if (top < 0) return []
  const columns = named(lines[top])
  const all = lines[top].map(middle)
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
    const taken = underHeader(line, columns, all)
    const strike = taken.get(strikeAt)?.value
    if (!strike || strike <= 0) return []
    return parts.flatMap(({ side, columns: own }) => {
      const quote: ShotQuote = { right: side, strike }
      for (const { name, x } of own) {
        const value = taken.get(x)?.value
        if (value !== undefined && (value >= 0 || SIGNED.includes(name))) quote[name] = value
      }
      tidyGreeks(quote, side)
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
const findDate = (text: string, today = new Date()) => {
  for (const [pattern, order] of DATES) {
    const match = pattern.exec(text)
    if (!match) continue
    const [year, month, day] = order(match)
    // In "Jan 29 57.5 Put" the 57 is a strike and not a year.
    const ahead = Number(year.slice(-2)) - (today.getFullYear() % 100)
    if (ahead < -1 || ahead > 5 || /^(\.\d|\s*(?:puts?|calls?|c|p)\b)/i.test(text.slice(match.index + match[0].length))) continue
    const number = /\d/.test(month) ? Number(month) : MONTHS.indexOf(month.toLowerCase()) + 1
    if (number >= 1 && number <= 12 && Number(day) >= 1 && Number(day) <= 31)
      return { day: `${year.length === 2 ? '20' : ''}${year}-${String(number).padStart(2, '0')}-${day.padStart(2, '0')}`, text: match[0] }
  }
  // "Jan 29" without a year is the next one.
  const short = new RegExp(`\\b(${MONTHS.join('|')})[a-z]*\\.?\\s?(\\d{1,2})\\b(?!\\.\\d)`, 'i').exec(text)
  if (!short || Number(short[2]) < 1 || Number(short[2]) > 31) return
  const end = `-${String(MONTHS.indexOf(short[1].toLowerCase()) + 1).padStart(2, '0')}-${short[2].padStart(2, '0')}`
  const year = today.getFullYear()
  return { day: `${year}${end}` >= today.toISOString().slice(0, 10) ? `${year}${end}` : `${year + 1}${end}`, text: short[0] }
}

const NOT_TICKERS = new Set(['BUY', 'SELL', 'BOT', 'SLD', 'SOLD', 'LONG', 'SHORT', 'PUT', 'CALL', 'PUTS', 'CALLS', 'C', 'P', 'OPT', 'BAG', 'STK', 'LMT', 'MKT', 'LIMIT', 'DAY', 'GTC',
  'USD', 'SMART', 'OPEN', 'CLOSE', 'BULL', 'BEAR', 'IRON', 'VERTICAL', 'SPREAD', 'CREDIT', 'DEBIT', 'NET', 'BID', 'ASK', 'MID', 'QTY', ...MONTHS.map((m) => m.toUpperCase())])
const tickersIn = (line: string) => line.split(/\s+/).filter((word) => /^[A-Z]{1,5}$/.test(word) && !NOT_TICKERS.has(word))

const priceIn = (text: string) => {
  const price = /(?:@|lmt|limit|credit|debit)\s*[-−–]?\s*\$?\s*(\d*\.?\d+)/i.exec(text)?.[1] ?? /(?:^|\s)[-−–]?\$?(\d*\.\d+)\b/.exec(text)?.[1]
  return price === undefined ? undefined : pointPrice(price)
}
/** "SELL 2 ..." before the option, or a signed position such as "-2" anywhere on the line. */
const countIn = (before: string, all: string) => {
  const found = /\b(?:buy|sell|bot|bought|sold|sld|long|short)\s+[-+−–]?(\d{1,3})\b(?![./])/i.exec(before)?.[1] ?? /(?:^|\s)[-+−–]([1-9]\d{0,2})(?=\s|$)/.exec(all)?.[1]
  return found === undefined || Number(found) < 1 ? undefined : Number(found)
}

/** One line that names a whole strategy with its strikes. */
const findCombo = (line: string): { combo: ShotCombo; price?: number; contracts?: number } | undefined => {
  const rest = line.replace(findDate(line)?.text ?? '\0', ' ')
  const list = /\b\d{1,5}(?:\.\d+)?(?:\s?\/\s?\d{1,5}(?:\.\d+)?){1,3}(?![\d/])/.exec(rest)
  if (!list) return
  const strikes = [...new Set(list[0].split('/').map(Number))].sort((a, b) => a - b)
  const [put, call] = [/\bputs?\b/i.test(rest), /\bcalls?\b/i.test(rest)]
  const sold = /\b(sell|sold|sld|short|credit)\b/i.test(rest)
  const bought = /\b(buy|bot|bought|long|debit)\b/i.test(rest)
  let id: ShotCombo['id'] | undefined
  if (/condor/i.test(rest)) id = strikes.length === 4 ? 'iron_condor' : undefined
  else if (/butterfly/i.test(rest)) id = /iron/i.test(rest) && strikes.length === 3 ? 'iron_butterfly' : undefined
  else if (strikes.length === 2 && put !== call) {
    // TWS "buys" a credit spread at a negative price, so the name of the strategy decides before the side does.
    const up = /\bbull\b/i.test(rest) ? true : /\bbear\b/i.test(rest) ? false : sold !== bought ? sold === put : undefined
    id = up === undefined ? undefined : put ? (up ? 'bull_put' : 'put_debit') : up ? 'call_debit' : 'bear_call'
  }
  if (!id) return
  return { combo: { id, strikes: id === 'iron_butterfly' ? [strikes[0], strikes[1], strikes[1], strikes[2]] : strikes },
    price: priceIn(rest.slice(list.index + list[0].length)), contracts: countIn(rest.slice(0, list.index), rest) }
}

const findLeg = (line: string): ShotLeg | undefined => {
  const rest = line.replace(findDate(line)?.text ?? '\0', ' ')
  const option = /(\d[\d,]*(?:\.\d+)?)\s*(call|put|c|p)\b/i.exec(rest)
  const strike = option && toNumber(option[1])
  if (!option || !strike) return
  // The word decides. A signed count counts only without a word, because Greeks and prices have signs too.
  const [sell, buy] = [/\b(sell|sold|sld|short)\b/i.test(rest), /\b(buy|bot|bought|long)\b/i.test(rest)]
  const signed = /(?:^|\s)([-+−–])[1-9]\d{0,2}(?=\s|$)/.exec(rest)?.[1]
  if (sell === buy && (sell || !signed)) return
  const sold = sell || (!buy && signed !== '+')
  const after = rest.slice(option.index + option[0].length)
  const [price, contracts] = [priceIn(after), countIn(rest.slice(0, option.index), rest)]
  return { right: option[2][0].toUpperCase() as 'C' | 'P', side: sold ? -1 : 1, strike, price, ...(contracts && { contracts }) }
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
  const combos = quotes.length ? [] : texts.flatMap((line) => findCombo(line) ?? [])
  const whole = combos.length === 1 ? combos[0] : undefined
  // A table of an order or of positions can also have Greeks, in columns under a header row.
  const top = lines.findIndex((line) => named(line).filter((c) => GREEKS.includes(c.name)).length >= 2)
  const greeksOf = (i: number, right: 'C' | 'P'): ShotGreeks => {
    if (top < 0 || i <= top) return {}
    const columns = named(lines[top]).filter((c) => GREEKS.includes(c.name))
    const taken = underHeader(lines[i], columns, lines[top].map(middle))
    return tidyGreeks(Object.fromEntries(columns.flatMap((c) => (taken.has(c.x) ? [[c.name, taken.get(c.x)!.value]] : []))) as ShotGreeks, right)
  }
  const legs = quotes.length || whole ? [] : texts.flatMap((line, i) => {
    const leg = findLeg(line)
    return leg ? [{ ...leg, ...greeksOf(i, leg.right) }] : []
  })
  const traded = texts.filter((line) => (whole ? findCombo(line) : findLeg(line)))
  const counts = new Set(legs.map((l) => l.contracts))
  const net = /(?:limit\s*price|net\s*(?:credit|debit|price))[^\d\n]{0,12}(\d*\.?\d+)/i.exec(texts.filter((line) => !traded.includes(line)).join('\n'))?.[1]
  return {
    quotes, legs, combo: whole?.combo, expiration: findDate(text)?.day, tickers: traded.flatMap(tickersIn),
    contracts: whole ? whole.contracts : counts.size === 1 ? [...counts][0] : undefined,
    limit: whole?.price ?? (net === undefined || quotes.length ? undefined : pointPrice(net)),
    account: {
      size: amount(text, [/net\s*liq\w*(?:\s*value)?/, /account\s*value/]),
      cash: amount(text, [/available\s*funds/, /settled\s*cash/, /total\s*cash(?:\s*(?:value|balance))?/, /\bcash(?:\s*(?:value|balance))?/]),
    },
  }
}
