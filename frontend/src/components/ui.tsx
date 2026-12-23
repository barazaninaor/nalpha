import type { ReactNode } from 'react'

export const Title = ({ children, note }: { children: ReactNode; note?: ReactNode }) => (
  <header className="page-title">
    <h1>{children}</h1>
    {note && <p>{note}</p>}
  </header>
)

export const Card = ({ title, children, className = '' }: { title?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`card ${className}`}>
    {title && <h2>{title}</h2>}
    {children}
  </section>
)

export const Stat = ({ name, value, note, tone = '' }: { name: string; value: ReactNode; note?: ReactNode; tone?: string }) => (
  <div className="card stat">
    <span className="stat-name">{name}</span>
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
      <div><span>{name}</span><span>{text}</span></div>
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

type Sort = { by: string; down: boolean }

/** Column headings listed in `keys` become buttons that sort by that column. */
export const Table = ({ head, children, keys = {}, sort, onSort }: {
  head: ReactNode[]; children: ReactNode; keys?: Record<number, string>; sort?: Sort; onSort?: (by: string) => void
}) => (
  <div className="table-wrap">
    <table>
      <thead><tr>{head.map((cell, i) => {
        const active = sort && keys[i] === sort.by
        return (
          <th key={i} scope="col" aria-sort={active ? (sort.down ? 'descending' : 'ascending') : undefined}>
            {keys[i] ? (
              <button className={`sort ${active ? 'on' : ''}`} onClick={() => onSort?.(keys[i])}>
                {cell} <span aria-hidden="true">{active ? (sort.down ? '▼' : '▲') : '↕'}</span>
              </button>
            ) : cell}
          </th>
        )
      })}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>
)
