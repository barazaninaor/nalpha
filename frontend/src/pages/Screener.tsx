import { useEffect, useState } from 'react'
import { useApi } from '../api'
import { CalculatorWindow } from '../components/CalculatorWindow'
import { Checklists } from '../components/Checklists'
import { Card, Loading, Table, Title, type Value } from '../components/ui'
import { dateTime, label, signedPercent, titleCase, tone } from '../format'
import { clearOf, daysTo, isIdea, useStored } from '../screener'
import type { ScreenerData, ScreenerRow } from '../types'

const HEAD = ['Symbol', '1M', 'Last', 'Today', 'Liquidity', 'Beta', 'IV Rank', 'RSI', 'Techs', '3M', '6M', '12M', '52w Range', 'Earnings', 'Ex-Div']
const SOURCE = { ibkr: 'Live prices from IBKR', yahoo: 'Prices from Yahoo, about 15 minutes late' }

type Rule = [name: string, test: (row: ScreenerRow) => boolean]
const inside = (value: number | null, low: number, high: number) => value !== null && value >= low && value <= high
const within = (day: string | null, days: number) => inside(daysTo(day), 0, days)
const RULES: Record<string, { name: string; options: Record<string, Rule> }> = {
  liquidity: { name: 'Liquidity', options: Object.fromEntries([1, 2, 3, 4, 5].map((n): [string, Rule] =>
    [String(n), [n === 5 ? '5 bars' : `${n} bars or more`, (r) => (r.liquidity ?? -1) >= n]])) },
  iv_rank: { name: 'IV Rank', options: {
    high: ['50 or more', (r) => inside(r.iv_rank, 50, 100)], extreme: ['70 or more', (r) => inside(r.iv_rank, 70, 100)],
    low: ['Below 50', (r) => inside(r.iv_rank, 0, 49)], lowest: ['Below 20', (r) => inside(r.iv_rank, 0, 19)] } },
  rsi: { name: 'RSI', options: {
    oversold: ['30 or less', (r) => inside(r.rsi, 0, 30)], middle: ['31 to 69', (r) => inside(r.rsi, 31, 69)],
    overbought: ['70 or more', (r) => inside(r.rsi, 70, 100)] } },
  range52: { name: '52w Range', options: {
    low: ['Lowest fifth', (r) => inside(r.range52, 0, 20)], middle: ['Middle', (r) => inside(r.range52, 21, 79)],
    high: ['Highest fifth', (r) => inside(r.range52, 80, 100)] } },
  earnings: { name: 'Earnings', options: {
    week: ['Within 7 days', (r) => within(r.earnings, 7)], month: ['Within 30 days', (r) => within(r.earnings, 30)],
    clear: ['Not within 45 days', (r) => clearOf(r.earnings)] } },
  ex_dividend: { name: 'Ex-Div', options: {
    week: ['Within 7 days', (r) => within(r.ex_dividend, 7)], month: ['Within 30 days', (r) => within(r.ex_dividend, 30)],
    clear: ['Not within 45 days', (r) => clearOf(r.ex_dividend)] } },
}

type Filters = { starred: boolean; ideas: boolean; etfs: boolean; group: string; rules: Record<string, string> }
const NONE: Filters = { starred: false, ideas: false, etfs: false, group: '', rules: {} }
const PRESETS: Record<string, Filters> = {
  'Sell premium': { ...NONE, rules: { liquidity: '3', iv_rank: 'high', earnings: 'clear' } },
  'Liquid ETFs': { ...NONE, etfs: true, rules: { liquidity: '3' } },
  'Oversold and liquid': { ...NONE, rules: { liquidity: '3', rsi: 'oversold' } },
  'Overbought and liquid': { ...NONE, rules: { liquidity: '3', rsi: 'overbought' } },
  'Earnings this week': { ...NONE, rules: { earnings: 'week' } },
}

const Line = ({ values }: { values: number[] }) => {
  if (values.length < 2) return <>–</>
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const y = (v: number) => 26 - ((v - low) / (high - low || 1)) * 24
  return (
    <svg className={`spark ${tone(values.at(-1)! - values[0])}`} viewBox="0 0 80 28" aria-hidden="true">
      <line x1="0" x2="80" y1={y(values[0])} y2={y(values[0])} />
      <polyline points={values.map((v, i) => `${(i / (values.length - 1)) * 80},${y(v)}`).join(' ')} />
    </svg>
  )
}

const Bars = ({ colors, text }: { colors: string[]; text: string }) => (
  <span className="bars" role="img" aria-label={text} title={text}>{colors.map((c, i) => <i key={i} className={c} />)}</span>
)
const filled = (count: number, of: number, color: string) => Array.from({ length: of }, (_, i) => (i < count ? color : ''))
const Percent = ({ value, digits = 1 }: { value: number | null; digits?: number }) =>
  value === null ? <td>–</td> : <td className={tone(value)}>{signedPercent(value, digits)}</td>
const Days = ({ day }: { day: string | null }) => {
  const left = daysTo(day)
  return <td title={day ?? undefined}>{left === null || left < 0 ? '–' : `${left}d`}</td>
}

const cells = (r: ScreenerRow): Value[] => [r.symbol, r.month.length > 1 ? r.month.at(-1)! / r.month[0] : null, r.last, r.today_pct,
  r.liquidity, r.beta, r.iv_rank, r.rsi, r.techs && r.techs[0] - r.techs[2], r.m3, r.m6, r.m12, r.range52, daysTo(r.earnings), daysTo(r.ex_dividend)]

export const Screener = () => {
  const { data, error, slow, reload } = useApi<ScreenerData>('/screener')
  const [filters, setFilters] = useStored('nalpha_filters', NONE)
  const [stars, setStars] = useStored<string[]>('nalpha_stars', [])
  const [search, setSearch] = useState('')
  const [chosen, setChosen] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    const timer = setInterval(reload, 5 * 60_000)
    return () => clearInterval(timer)
  }, [reload])
  if (!data) return <Loading slow={slow} error={error} />
  if (!data.updated_at || !data.source) return <><Title>Screener</Title><Card><p className="muted">The symbols have not been measured yet.</p></Card></>

  const row = data.rows.find((r) => r.symbol === chosen) ?? null
  const text = search.trim().toLowerCase()
  const shown = data.rows.filter((r) =>
    (!filters.starred || stars.includes(r.symbol)) && (!filters.ideas || isIdea(r)) && (!filters.etfs || r.kind === 'etf')
    && (!filters.group || r.group === filters.group)
    && Object.entries(filters.rules).every(([key, option]) => !option || RULES[key].options[option][1](r))
    && (!text || r.symbol.toLowerCase().startsWith(text) || r.name.toLowerCase().includes(text)))
  const groups = [...new Set(data.rows.map((r) => r.group))].sort()
  const toggle = (key: 'starred' | 'ideas' | 'etfs', name: string) => (
    <button className={`chip ${filters[key] ? 'on' : ''}`} aria-pressed={filters[key]} onClick={() => setFilters({ ...filters, [key]: !filters[key] })}>{name}</button>
  )
  const choose = (symbol: string) => {
    setChosen(symbol)
    setOpen(true)
  }
  const copy = () => navigator.clipboard.writeText(shown.map((r) => r.symbol).join(' ')).then(() => {
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }).catch(() => undefined)
  const active = JSON.stringify(filters) !== JSON.stringify(NONE)

  return (
    <>
      <Title note={`Filter and rank all available symbols. ${SOURCE[data.source]}. Updated ${dateTime(data.updated_at)}.`}>Screener</Title>
      <div className="screener"><Checklists row={row} onCalculate={() => setOpen(true)} /></div>
      {open && row && <CalculatorWindow key={row.symbol} row={row} onClose={() => setOpen(false)} />}
      <Card className="screener">
        <div className="chips">
          {toggle('starred', '★ Watchlist')}{toggle('ideas', 'Ideas')}{toggle('etfs', 'ETFs')}
          <select aria-label="Symbols" className={filters.group ? 'on' : ''} value={filters.group} onChange={(e) => setFilters({ ...filters, group: e.target.value })}>
            <option value="">Symbols</option>{groups.map((g) => <option key={g} value={g}>{titleCase(label(g))}</option>)}
          </select>
          {Object.entries(RULES).map(([key, { name, options }]) => (
            <select key={key} aria-label={name} className={filters.rules[key] ? 'on' : ''} value={filters.rules[key] ?? ''}
              onChange={(e) => {
                const { [key]: _, ...others } = filters.rules
                setFilters({ ...filters, rules: e.target.value ? { ...others, [key]: e.target.value } : others })
              }}>
              <option value="">{name}</option>
              {Object.entries(options).map(([id, [option]]) => <option key={id} value={id}>{name}: {option}</option>)}
            </select>
          ))}
        </div>
        <div className="chips">
          <select aria-label="Presets" value="" onChange={(e) => setFilters(PRESETS[e.target.value])}>
            <option value="">Presets</option>{Object.keys(PRESETS).map((p) => <option key={p} value={p}>{titleCase(p)}</option>)}
          </select>
          <input type="search" placeholder="Search" aria-label="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
          <button className="chip" onClick={copy}>{copied ? 'Copied' : 'Copy Symbols'}</button>
          {active && <button className="link" onClick={() => setFilters(NONE)}>Clear Filters</button>}
          <span className="muted">{shown.length} of {data.rows.length} symbols</span>
        </div>
        {shown.length === 0 ? <p className="muted">No symbol passes these filters.</p> : (
          <Table head={HEAD} sortBy={HEAD.indexOf('IV Rank')} values={shown.map(cells)}>
            {shown.map((r) => (
              <tr key={r.symbol} className={r.symbol === chosen ? 'selected' : ''}>
                <th scope="row" className="name">
                  <button className={`star ${stars.includes(r.symbol) ? 'on' : ''}`} aria-pressed={stars.includes(r.symbol)} aria-label={`Watch ${r.symbol}`}
                    onClick={() => setStars(stars.includes(r.symbol) ? stars.filter((s) => s !== r.symbol) : [...stars, r.symbol])}>★</button>
                  <button className="link" onClick={() => choose(r.symbol)}>{r.symbol}</button> <span title={r.name}>{r.name}</span>
                </th>
                <td><Line values={r.month} /></td>
                <td>{r.last?.toFixed(2) ?? '–'}</td>
                <Percent value={r.today_pct} digits={2} />
                <td>{r.liquidity === null ? '–' : <Bars colors={filled(r.liquidity, 5, 'g')} text={`${r.liquidity} of 5, typical spread ${r.spread_pct}%`} />}</td>
                <td>{r.beta?.toFixed(2) ?? '–'}</td>
                <td>{r.iv_rank === null ? '–' : <><Bars colors={filled(Math.round(r.iv_rank / 10), 10, 'c')} text={`IV Rank ${r.iv_rank}, IV ${r.iv}%`} /> {r.iv_rank}</>}</td>
                <td>{r.rsi ?? '–'}</td>
                <td>{r.techs ? <Bars colors={r.techs.flatMap((n, i) => Array<string>(n).fill(['g', '', 'r'][i]))}
                  text={`${r.techs[0]} bullish, ${r.techs[1]} neutral, ${r.techs[2]} bearish rules`} /> : '–'}</td>
                <Percent value={r.m3} /><Percent value={r.m6} /><Percent value={r.m12} />
                <td>{r.range52 === null ? '–' : `${r.range52}%`}</td>
                <Days day={r.earnings} /><Days day={r.ex_dividend} />
              </tr>
            ))}
          </Table>
        )}
        <p className="muted">Ideas pass the steps that data can answer: 3 liquidity bars, IV Rank 50 or more, and no known earnings within 45 days.
          Beta compares the past year with SPY. Techs counts bullish, neutral and bearish rules on the chart.
          The watchlist and the checklists are saved in this browser only. Click a symbol to open its chart and the Calculator. Nothing here is a recommendation.</p>
      </Card>
    </>
  )
}
