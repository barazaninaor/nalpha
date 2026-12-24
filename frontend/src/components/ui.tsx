import { Children, useState, type ReactNode } from 'react'
import { titleCase } from '../format'

export const Title = ({ children, note }: { children: ReactNode; note?: ReactNode }) => (
  <header className="page-title">
    <h1>{children}</h1>
    {note && <p>{note}</p>}
  </header>
)

export const Card = ({ title, children, className = '' }: { title?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`card ${className}`}>
    {title && <h2>{typeof title === 'string' ? titleCase(title) : title}</h2>}
    {children}
  </section>
)

export const Stat = ({ name, value, note, tone = '' }: { name: string; value: ReactNode; note?: ReactNode; tone?: string }) => (
  <div className="card stat">
    <span className="stat-name">{titleCase(name)}</span>
    <strong className={tone}>{value}</strong>
    {note && <span className="stat-note">{note}</span>}
  </div>
)

export const Badge = ({ children, tone = '' }: { children: ReactNode; tone?: string }) => (
  <span className={`badge ${tone}`}>{children}</span>
)

/** How much of a limit is used. */
export const Meter = ({ name, used, limit, text }: { name: string; used: number; limit: number; text: string }) => {
  const share = Math.min(Math.abs(used) / limit, 1)
  return (
    <div className="meter">
      <div><span>{titleCase(name)}</span><span>{text}</span></div>
      <div className="meter-track" role="meter" aria-label={name} aria-valuenow={Math.round(share * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className={share > 0.85 ? 'hot' : ''} style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  )
}

export const Loading = ({ slow, error }: { slow?: boolean; error?: string }) =>
  error ? (
    <div className="card notice" role="alert">{error}</div>
  ) : (
    <div className="spinner-container" role="status">
      <div className="spinner-ring" />
      <p>{slow ? 'Waking up the server. This can take up to a minute.' : 'Loading'}</p>
    </div>
  )

export type Value = string | number | null | undefined

/** Empty values stay at the bottom in both directions, and numbers come before text. */
const compare = (x: Value, y: Value, down: boolean) => {
  const [noX, noY] = [x == null || x === '', y == null || y === '']
  if (noX || noY) return Number(noX) - Number(noY)
  const order = typeof x === 'number' && typeof y === 'number' ? x - y
    : typeof x === 'string' && typeof y === 'string' ? x.localeCompare(y)
      : typeof x === 'number' ? -1 : 1
  return down ? -order : order
}

const DATE = /^\d{4}-\d\d-\d\d/
/** Numbers and dates start from the highest, text starts from A. */
const startsDown = (values: Value[]) => {
  const first = values.find((v) => v != null && v !== '')
  return typeof first === 'number' || DATE.test(String(first))
}

/** Sorts by any column. `values` holds the raw value of every cell, one list per row in `children`.
 *  The first `pinned` rows always stay on top. */
export const Table = ({ head, values, children, sortBy, pinned = 0 }: {
  head: string[]; values: Value[][]; children: ReactNode; sortBy?: number; pinned?: number
}) => {
  const [sort, setSort] = useState(sortBy === undefined ? null : { by: sortBy, down: true })
  const rows = Children.toArray(children)
  const order = rows.map((_, i) => i)
  if (sort) order.sort((a, b) =>
    Number(b < pinned) - Number(a < pinned) || compare(values[a][sort.by], values[b][sort.by], sort.down) || a - b)
  const choose = (by: number) =>
    setSort({ by, down: sort?.by === by ? !sort.down : startsDown(values.map((v) => v[by])) })
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{head.map((cell, i) => {
          const active = sort?.by === i
          return (
            <th key={i} scope="col" aria-sort={active ? (sort.down ? 'descending' : 'ascending') : undefined}>
              <button className={`sort ${active ? 'on' : ''}`} onClick={() => choose(i)}>
                {titleCase(cell)} <span aria-hidden="true">{active ? (sort.down ? '▼' : '▲') : '↕'}</span>
              </button>
            </th>
          )
        })}</tr></thead>
        <tbody>{order.map((i) => rows[i])}</tbody>
      </table>
    </div>
  )
}
