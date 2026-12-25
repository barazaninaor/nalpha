import { useState } from 'react'
import { Link } from 'react-router-dom'
import { titleCase } from '../format'
import { today, useStored } from '../screener'
import { TRACKS } from '../tracks'
import type { ScreenerRow } from '../types'
import { Card } from './ui'

export const Checklists = ({ row, onCalculate }: { row: ScreenerRow | null; onCalculate: () => void }) => {
  const [chosen, setChosen] = useStored('nalpha_track', 'entry')
  const [ticks, setTicks] = useStored<Record<string, string[]>>('nalpha_checklists', {})
  const [open, setOpen] = useState<string | null>(null)
  const track = TRACKS.find((t) => t.id === chosen) ?? TRACKS[1]
  const key = track.perSymbol ? `${track.id}:${row?.symbol ?? ''}` : `${track.id}:${today()}`
  const done = ticks[key] ?? []
  const save = (steps: string[]) => {
    const { [key]: _, ...others } = ticks
    setTicks(steps.length ? { ...others, [key]: steps } : others)
  }
  return (
    <Card title={<>Trade Checklists {track.perSymbol && <span className="accent">{row ? `· ${row.symbol} ${row.name}` : ''}</span>}</>} className="tracks">
      <div className="actions left" role="group" aria-label="Track">
        {TRACKS.map((t) => (
          <button key={t.id} className={`chip ${t === track ? 'on' : ''}`} aria-pressed={t === track} onClick={() => setChosen(t.id)}>{t.name}</button>
        ))}
      </div>
      <p className="use">
        {track.use} {track.perSymbol && !row && 'Select a symbol in the table to fill in what the data already knows.'}{' '}
        <b>{done.length} of {track.steps.length} done.</b>{' '}
        {done.length > 0 && <button className="link" onClick={() => save([])}>Start Again</button>}
      </p>
      <ol className="steps">
        {track.steps.map((step) => {
          const answer = row && step.check?.(row)
          const id = `${track.id}-${step.id}`
          return (
            <li key={id}>
              <input id={id} type="checkbox" checked={done.includes(step.id)}
                onChange={(e) => save(e.target.checked ? [...done, step.id] : done.filter((d) => d !== step.id))} />
              <div>
                <label htmlFor={id}>{titleCase(step.title)}</label>
                <span className="ask">{step.ask}</span>
                <button className="learn" aria-expanded={open === id} onClick={() => setOpen(open === id ? null : id)}>
                  {open === id ? 'Hide' : 'Learn'}
                </button>
                {answer && <p className={`answer ${answer.ok === null ? '' : answer.ok ? 'up' : 'down'}`}>
                  {answer.ok === null ? '' : answer.ok ? 'Pass: ' : 'Fail: '}{answer.text}</p>}
                {step.size && (row ? <button className="learn go" onClick={onCalculate}>Open Calculator</button> : <Link className="learn go" to="/calculator">Open Calculator</Link>)}
                {open === id && <ul className="learn-text">{step.know.map((k) => <li key={k}>{k}</li>)}</ul>}
              </div>
            </li>
          )
        })}
      </ol>
    </Card>
  )
}
