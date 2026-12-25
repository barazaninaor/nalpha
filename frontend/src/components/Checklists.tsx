import { useState } from 'react'
import { money, titleCase } from '../format'
import { today, useStored } from '../screener'
import { TRACKS } from '../tracks'
import type { ScreenerRow } from '../types'
import { Card } from './ui'

const Size = () => {
  const [form, setForm] = useStored('nalpha_size', { account: 10000, risk: 2, width: 5, credit: 1.2 })
  const field = (key: keyof typeof form, name: string, step: number) => (
    <label>{name}
      <input type="number" min="0" step={step} value={form[key] || ''} onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })} />
    </label>
  )
  const loss = (form.width - form.credit) * 100
  const valid = form.credit > 0 && loss > 0
  const contracts = valid ? Math.floor((form.account * form.risk) / 100 / loss) : 0
  return (
    <div className="size">
      <div className="filters">
        {field('account', 'Account ($)', 500)}{field('risk', 'Risk per Trade (%)', 0.5)}
        {field('width', 'Spread Width ($)', 0.5)}{field('credit', 'Credit ($)', 0.05)}
      </div>
      <p>{!valid ? 'The credit must be above zero and below the width.'
        : contracts === 0 ? `One contract can lose ${money(loss)}, more than your limit of ${money((form.account * form.risk) / 100)}. Use narrower strikes or skip.`
          : `Up to ${contracts} contract${contracts > 1 ? 's' : ''}: earn at most ${money(contracts * form.credit * 100)}, lose at most ${money(contracts * loss)}. To break even you must win ${((100 * loss) / (form.width * 100)).toFixed(0)}% of such trades, if each is held to its limit.`}</p>
    </div>
  )
}

export const Checklists = ({ row }: { row: ScreenerRow | null }) => {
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
                {step.size && <Size />}
                {open === id && <ul className="learn-text">{step.know.map((k) => <li key={k}>{k}</li>)}</ul>}
              </div>
            </li>
          )
        })}
      </ol>
    </Card>
  )
}
