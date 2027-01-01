import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { shortDate, titleCase } from '../format'
import type { Trigger, Watched, Watchlist } from '../types'
import { firstEntry, METRICS, nowText, STARS, statusText, triggerText } from '../watch'
import { useWatchlists, type Change } from '../watchlists'
import { Card, Table } from './ui'

const Status = ({ item }: { item: Watched }) =>
  <b className={item.met ? 'up' : ''}>{titleCase(statusText(item))}</b>

/** One symbol inside one list: the reason and the number to wait for. */
const Entry = ({ list, item, change }: { list: Watchlist; item: Watched; change: Change }) => {
  const [note, setNote] = useState(item.note)
  const [metric, setMetric] = useState<Trigger['metric'] | ''>(item.trigger?.metric ?? '')
  const [side, setSide] = useState<Trigger['side']>(item.trigger?.side ?? 'above')
  const [value, setValue] = useState(item.trigger ? String(item.trigger.value) : '')
  const [busy, setBusy] = useState(false)
  const trigger = metric ? { metric, side, value: Number(value) } : null
  const complete = !metric || (value !== '' && Number(value) >= 0)
  const same = note.trim() === item.note && triggerText(trigger) === triggerText(item.trigger)
  const run = async (path: string, body?: object) => {
    setBusy(true)
    await change(`${list.id}/symbols/${item.symbol}${path}`, body)
    setBusy(false)
  }
  return (
    <form className="watch-entry" onSubmit={(e) => { e.preventDefault(); void run('', { note, trigger }) }}>
      <label className="wide">Why it is Here<input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></label>
      <label>Wait For<select value={metric} onChange={(e) => setMetric(e.target.value as Trigger['metric'] | '')}>
        <option value="">Nothing</option>{Object.entries(METRICS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      {metric && <>
        <label>Number<input type="number" min="0" step="any" required value={value} onChange={(e) => setValue(e.target.value)} /></label>
        <label>Side<select value={side} onChange={(e) => setSide(e.target.value as Trigger['side'])}><option value="above">Or More</option><option value="below">Or Less</option></select></label>
      </>}
      <button className="chip" disabled={busy || same || !complete}>{busy ? 'Saving' : same ? 'Saved' : 'Save'}</button>
      <button type="button" className="link" disabled={busy} onClick={() => run('/delete')}>Remove</button>
      <p>Added {shortDate(item.added_on)}.{item.trigger && <> Now {nowText(item)}: <Status item={item} />.</>}</p>
    </form>
  )
}

/** All lists of one symbol. */
export const WatchWindow = ({ symbol, lists, error, change, onClose }: {
  symbol: string; lists: Watchlist[]; error: string; change: Change; onClose: () => void
}) => {
  const box = useRef<HTMLDialogElement>(null)
  useEffect(() => box.current?.showModal(), [])
  return (
    <dialog ref={box} className="window small" aria-label={`Watchlists of ${symbol}`} onClose={onClose}>
      <header><h2>{symbol} <span>Watchlists</span></h2><button className="chip" onClick={() => box.current?.close()}>Close</button></header>
      <div className="window-body">
        {error && <p className="down" role="alert">{error}</p>}
        {lists.map((list) => {
          const item = list.items.find((i) => i.symbol === symbol)
          return (
            <section key={list.id} className="card">
              <div className="watch-head"><h3>{list.name}</h3>
                {!item && <button className="chip" onClick={() => change(`${list.id}/symbols/${symbol}`, firstEntry(list.id))}>Add</button>}</div>
              {item && <Entry list={list} item={item} change={change} />}
            </section>
          )
        })}
      </div>
    </dialog>
  )
}

/** Name field for a new list or a new name. */
const NameForm = ({ first, onSave, onClose }: { first: string; onSave: (name: string) => Promise<boolean>; onClose: () => void }) => {
  const [name, setName] = useState(first)
  return (
    <form className="chips" onSubmit={async (e) => { e.preventDefault(); if (await onSave(name.trim())) onClose() }}>
      <input autoFocus aria-label="List name" placeholder="List Name" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
      <button className="chip" disabled={!name.trim()}>Save</button><button type="button" className="link" onClick={onClose}>Cancel</button>
    </form>
  )
}

/** The chosen list with its notes and triggers, and the buttons that change lists. */
export const ListPanel = ({ list, change, onPick, onSymbol, onEdit }: {
  list: Watchlist | undefined; change: Change; onPick: (id: string) => void; onSymbol: (symbol: string) => void; onEdit: (symbol: string) => void
}) => {
  const [task, setTask] = useState<'' | 'new' | 'rename' | 'delete'>('')
  const save = async (name: string) => {
    const id = task === 'rename' && list ? list.id : crypto.randomUUID()
    const done = await change(id, { name })
    if (done) onPick(id)
    return done
  }
  return (
    <div className="watch">
      <div className="chips">
        <button className="chip" onClick={() => setTask('new')}>New List</button>
        {list && <button className="chip" onClick={() => setTask('rename')}>Rename List</button>}
        {list && list.id !== STARS && <button className="chip" onClick={() => setTask('delete')}>Delete List</button>}
      </div>
      {(task === 'new' || task === 'rename') && <NameForm key={task} first={task === 'rename' ? list?.name ?? '' : ''} onSave={save} onClose={() => setTask('')} />}
      {task === 'delete' && list && <p role="alert">Delete {list.name}{list.items.length ? ` with ${list.items.length} symbol${list.items.length === 1 ? '' : 's'} and their notes` : ''}?{' '}
        <button className="chip" onClick={async () => { if (await change(`${list.id}/delete`)) onPick(''); setTask('') }}>Delete</button>{' '}
        <button className="link" onClick={() => setTask('')}>Cancel</button></p>}
      {list && (list.items.length ? (
        <Table head={['Symbol', 'Wait for', 'Now', 'Status', 'Why it is here', 'Added', 'Change']} values={list.items.map((i) => [i.symbol, i.trigger && triggerText(i.trigger), i.trigger && i.now, i.trigger && statusText(i), i.note, i.added_on, null])}>
          {list.items.map((i) => (
            <tr key={i.symbol}>
              <th scope="row"><button className="link" onClick={() => onSymbol(i.symbol)}>{i.symbol}</button></th>
              <td>{triggerText(i.trigger)}</td><td>{nowText(i)}</td><td><Status item={i} /></td><td className="wide">{i.note || '–'}</td><td>{shortDate(i.added_on)}</td>
              <td><button className="link" aria-label={`Change ${i.symbol}`} onClick={() => onEdit(i.symbol)}>Edit</button></td>
            </tr>
          ))}
        </Table>
      ) : <p className="muted">This list is empty. While it is chosen, the star of a symbol adds it here. Search for a symbol below.</p>)}
    </div>
  )
}

/** For the Dashboard: which symbols reached the number the owner waited for. */
export const Reached = () => {
  const { lists, error } = useWatchlists()
  const all = (lists ?? []).flatMap((list) => list.items.map((item) => ({ list, item })))
  const waiting = all.filter(({ item }) => item.trigger).length
  const met = all.filter(({ item }) => item.met)
  return (
    <Card title="Reached on your watchlists">
      {error && <p className="down" role="alert">{error}</p>}
      {met.length ? (
        <Table head={['Symbol', 'List', 'Waited for', 'Now', 'Why it is here']} values={met.map(({ list, item }) => [item.symbol, list.name, triggerText(item.trigger), item.now, item.note])}>
          {met.map(({ list, item }) => (
            <tr key={list.id + item.symbol}><th scope="row"><Link to={`/calculator?symbol=${item.symbol}`}>{item.symbol}</Link></th>
              <td>{list.name}</td><td>{triggerText(item.trigger)}</td><td className="up">{nowText(item)}</td><td className="wide">{item.note || '–'}</td></tr>
          ))}
        </Table>
      ) : !error && <p>{!lists ? 'Loading.' : waiting ? `None of the ${waiting} symbols you wait for reached its number.` : 'No symbol has a number to wait for.'}</p>}
      <p className="muted">Choose a list in the <Link to="/screener">Screener</Link> to change it. Numbers are as fresh as the Screener.</p>
    </Card>
  )
}
