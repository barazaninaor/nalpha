import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { request, useApi } from '../api'
import { Screenshot } from '../components/Screenshot'
import { Badge, Card, Loading, Table, Title } from '../components/ui'
import { dateTime, label, money, shortDate, signedMoney, titleCase, tone } from '../format'
import { ACTIVE, usePolled } from '../ibkr'
import { emptyDraft, feesOf, fromShot, missing, receives, toEntry, TRADES, type Draft } from '../journal'
import { legText, STATUS, strategyName, useOwner } from '../owner'
import type { Shot } from '../shot'
import type { Entry, ScreenerData, Transaction } from '../types'

const SOURCE = { ibkr: 'IBKR', site: 'This site', screenshot: 'Screenshot', manual: 'Added by you' }
const STATES: typeof STATUS = { ...STATUS, partial: ['Partly filled', 'accent'], duplicate: ['Same as an order above', ''] }
const priceText = (value: number) => `${value >= 0 ? 'Received' : 'Paid'} ${Math.abs(value).toFixed(2)}`
/** The trading day in New York, which can be yesterday for the owner. */
const tradingDay = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const number = (text: string) => (text === '' ? undefined : Number(text))

type Editing = { id: string; source: 'screenshot' | 'manual'; draft: Draft }

const Form = ({ editing, symbols, busy, onChange, onSave, onClose }: {
  editing: Editing; symbols: string[]; busy: boolean; onChange: (draft: Draft) => void; onSave: () => void; onClose: () => void
}) => {
  const { draft } = editing
  const lacks = missing(draft, symbols)
  const paid = draft.price === undefined ? !receives(draft) : draft.price < 0
  const [side, setSide] = useState(paid)
  const pays = draft.price ? paid : side
  const at = <T,>(list: T[], i: number, value: T) => Object.assign([...list], { [i]: value })
  const kind = (change: Partial<Draft>) => {
    const next = { ...draft, ...change }
    setSide(!receives(next))
    onChange({ ...next, price: next.price === undefined ? undefined : Math.abs(next.price) * (receives(next) ? 1 : -1) })
  }
  return (
    <form className="calc" onSubmit={(e) => {
      e.preventDefault()
      onSave()
    }}>
      <div className="filters">
        <label>Symbol<input list="trade-symbols" value={draft.symbol} onChange={(e) => onChange({ ...draft, symbol: e.target.value.trim().toUpperCase() })} />
          <datalist id="trade-symbols">{symbols.map((s) => <option key={s} value={s} />)}</datalist></label>
        <label>Strategy<select value={draft.strategy} onChange={(e) => kind({ strategy: e.target.value, strikes: [], prices: [] })}>
          {Object.entries(TRADES).map(([id, s]) => <option key={id} value={id}>{titleCase(s.name)}</option>)}</select></label>
        <label>Action<select value={draft.closing ? 'close' : 'open'} onChange={(e) => kind({ closing: e.target.value === 'close' })}><option value="open">Open</option><option value="close">Close</option></select></label>
        <label>Day of the Trade<input type="date" max={tradingDay()} value={draft.traded_on} onChange={(e) => onChange({ ...draft, traded_on: e.target.value })} /></label>
        <label>Expiration<input type="date" value={draft.expiration} onChange={(e) => onChange({ ...draft, expiration: e.target.value })} /></label>
      </div>
      <div className="filters">
        {TRADES[draft.strategy].legs.map(([right, side], i) => (
          <label key={`${draft.strategy}${i}`}>{side === (draft.closing ? -1 : 1) ? 'Buy' : 'Sell'} {right === 'C' ? 'Call' : 'Put'}, Strike
            <input type="number" min="0" step="any" value={draft.strikes[i] ?? ''} onChange={(e) => onChange({ ...draft, strikes: at(draft.strikes, i, number(e.target.value)) })} /></label>
        ))}
        <label>Contracts<input type="number" min="1" step="1" value={draft.contracts ?? ''} onChange={(e) => onChange({ ...draft, contracts: number(e.target.value) })} /></label>
        <label>Money<select value={pays ? 'paid' : 'received'} onChange={(e) => {
          setSide(e.target.value === 'paid')
          if (draft.price !== undefined) onChange({ ...draft, price: Math.abs(draft.price) * (e.target.value === 'paid' ? -1 : 1) })
        }}><option value="received">Received</option><option value="paid">Paid</option></select></label>
        <label>Price ($ a Share)<input type="number" min="0" step="any" value={draft.price === undefined ? '' : Math.abs(draft.price)} onChange={(e) => {
          const value = number(e.target.value)
          onChange({ ...draft, price: value === undefined ? undefined : pays ? -value : value })
        }} /></label>
        <label>Fees ($)<input type="number" min="0" step="any" value={draft.fees ?? feesOf(draft)} onChange={(e) => onChange({ ...draft, fees: number(e.target.value) })} /></label>
      </div>
      {lacks.length > 0 && <p>Still missing: <b>{lacks.join(', ')}</b>.</p>}
      <div className="actions left">
        <button className="button" disabled={busy || lacks.length > 0}>{busy ? 'Saving' : 'Save to Table'}</button>
        <button type="button" className="button plain" onClick={onClose}>Cancel</button>
      </div>
    </form>
  )
}

const Details = ({ row, reload, onEdit, onDelete }: { row: Transaction; reload: () => void; onEdit: () => void; onDelete: () => void }) => {
  const [note, setNote] = useState(row.note)
  const [said, setSaid] = useState('')
  const [sure, setSure] = useState(false)
  const act = (path: string, body: unknown, done: string) => request(path, body).then(() => setSaid(done)).catch((e: Error) => setSaid(e.message)).finally(reload)
  const { context } = row
  const facts = context && [
    ['Price', context.last?.toFixed(2)], ['IV Rank', context.iv_rank], ['IV', context.iv && `${context.iv}%`], ['RSI', context.rsi], ['Earnings', context.earnings && shortDate(context.earnings)],
  ].filter(([, value]) => value != null)
  return (
    <Card title={`${row.symbol} ${strategyName(row.strategy)}, ${dateTime(row.at)}`} className="calc">
      <p>{row.legs.map((l) => `${l.quantity > 0 ? 'Bought' : 'Sold'} ${l.right ? `${l.strike}${l.right}` : 'shares'}${l.price === null ? '' : ` at ${l.price.toFixed(2)}`}`).join(', ')}. {row.confirmed ? 'Price and fees were confirmed by IBKR.' : 'Not confirmed by IBKR.'}</p>
      {facts && facts.length > 0 && <p>Known when you {row.source === 'site' ? 'sent it' : 'wrote it down'}: {facts.map(([name, value]) => `${name} ${value}`).join(', ')}.</p>}
      {row.message && <p>TWS says: {row.message}</p>}
      <label>Why Did You Make This Trade, and What Did You Learn?
        <textarea rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="actions left">
        <button className="button" disabled={note === row.note} onClick={() => act(`/owner/notes/${row.id}`, { text: note }, 'The note was saved.')}>Save Note</button>
        {row.entry && <button className="button plain" onClick={onEdit}>Edit</button>}
        {row.entry && <button className="button plain" onClick={() => (sure ? onDelete() : setSure(true))}>{sure ? 'Delete for Good' : 'Delete'}</button>}
        {row.source === 'site' && ACTIVE.includes(row.status) && !row.cancel && <button className="button plain" onClick={() => act(`/ibkr/orders/${row.id}/cancel`, {}, 'The request to cancel was sent.')}>Cancel Order</button>}
      </div>
      {said && <p role="status">{said}</p>}
    </Card>
  )
}

const draftOf = (e: Entry): Draft => ({ ...e, strikes: e.legs.map((l) => l.strike), prices: e.legs.map((l) => l.price ?? undefined) })

export const Transactions = () => {
  const { data, error, slow, reload } = usePolled<Transaction[]>('/owner/transactions', (rows) => (rows?.some((r) => ACTIVE.includes(r.status)) ? 3000 : 30_000))
  const { data: portfolio } = useOwner()
  const { data: screener } = useApi<ScreenerData>('/screener')
  const [editing, setEditing] = useState<Editing | null>(null)
  const [message, setMessage] = useState<ReactNode>(null)
  const [again, setAgain] = useState<Editing | null>(null) // the same trade is already in the table
  const [busy, setBusy] = useState(false)
  const [chosen, setChosen] = useState('')
  // The rows of the last answer stay on the page while newer ones are loading.
  const symbols = screener?.rows.map((r) => r.symbol) ?? []
  if (!data) return <Loading slow={slow} error={error} />
  const row = data.find((r) => r.id === chosen)

  const save = async (item: Editing, twice = false) => {
    setBusy(true)
    try {
      await request(`/owner/transactions/${item.id}`, { ...toEntry(item.draft), source: item.source, again: twice })
      const { symbol, contracts, price } = item.draft
      setMessage(<><span className="up">Saved to the table: {contracts} × {symbol} {titleCase(TRADES[item.draft.strategy].name)}{item.draft.closing ? ', closing' : ''}, {item.draft.strikes.join(' / ')}, {shortDate(item.draft.expiration)}, {priceText(price!).toLowerCase()} a share.</span>
        {item.source === 'screenshot' && ' Compare it with the picture. '}
        <button className="link" onClick={() => setEditing(item)}>Edit</button> or <button className="link" onClick={() => remove(item.id)}>delete it</button>.</>)
      setEditing(null)
      setAgain(null)
      setChosen(item.id)
    } catch (reason) {
      const text = (reason as Error).message
      setAgain(text.includes('already') ? item : null)
      setMessage(<span className="down">{text}.</span>)
    } finally {
      setBusy(false)
      reload()
    }
  }
  const remove = (id: string) => request(`/owner/transactions/${id}/delete`, {})
    .then(() => {
      setMessage('The trade was deleted.')
      setChosen('')
      setEditing(null)
    }).catch((e: Error) => setMessage(<span className="down">{e.message}</span>)).finally(reload)

  const onRead = (shot: Shot) => {
    const draft = fromShot(shot, tradingDay(), portfolio?.positions ?? [])
    setAgain(null)
    if (!draft) {
      setMessage(<span className="down">{shot.quotes.length ? 'This looks like an option chain, not a trade. ' : 'No known trade was found in the picture. '}Use a picture of the order or of the trade, or fill it in by hand.</span>)
      return
    }
    const item: Editing = { id: crypto.randomUUID(), source: 'screenshot', draft }
    const lacks = missing(draft, symbols)
    if (!lacks.length) return void save(item)
    setEditing(item)
    setMessage(<b>The picture did not show everything. Fill in the {lacks.join(', ')} below, and the trade will be saved.</b>)
  }
  return (
    <div className="own">
      <Title note="Every trade you make: from IBKR, from this site, from a picture or by hand.">Transactions</Title>
      <Card title="Add a trade" className="calc">
        <Screenshot onRead={onRead} message={message} text="A complete trade goes straight into the table below. This only writes it down, and sends no order.">
          {again && <button className="button plain" disabled={busy} onClick={() => save(again, true)}>It Is a Second Trade, Save it Too</button>}
        </Screenshot>
        {editing ? <Form key={editing.id} editing={editing} symbols={symbols} busy={busy} onChange={(draft) => setEditing({ ...editing, draft })} onSave={() => save(editing)} onClose={() => setEditing(null)} />
          : <button className="button" onClick={() => setEditing({ id: crypto.randomUUID(), source: 'manual', draft: emptyDraft(tradingDay()) })}>Fill in by Hand</button>}
      </Card>
      {row && <Details key={row.id} row={row} reload={reload} onDelete={() => remove(row.id)}
        onEdit={() => row.entry && setEditing({ id: row.id, source: row.source as Editing['source'], draft: draftOf(row.entry) })} />}
      <Card title={`All transactions (${data.length})`}>
        {data.length ? (
          <Table head={['Time', 'Symbol', 'Action', 'Strategy', 'Legs', 'Expires', 'Contracts', 'Price', 'Money', 'Fees', 'Result', 'Status', 'Source', 'Note']} sortBy={0}
            values={data.map((r) => [r.at, r.symbol, r.action, r.strategy, r.legs.map(legText).join(' '), r.expiration, r.contracts, r.price, r.cash, r.fees, r.result, r.status, r.source, r.note])}>
            {data.map((r) => (
              <tr key={r.id} className={r.id === chosen ? 'selected' : ''}>
                <th scope="row"><button className="link" onClick={() => setChosen(r.id === chosen ? '' : r.id)}>{dateTime(r.at)}</button></th>
                <td>{r.symbol}</td><td>{r.action ? <Badge tone={r.action === 'open' ? 'accent' : ''}>{label(r.action)}</Badge> : '–'}</td><td>{strategyName(r.strategy)}</td>
                <td className="mono">{r.legs.map(legText).join('  ')}</td><td>{r.expiration ? shortDate(r.expiration) : '–'}</td><td>{r.contracts}</td>
                <td>{r.action || r.status === 'duplicate' ? priceText(r.price) : `Limit ${Math.abs(r.price).toFixed(2)}`}</td><td className={r.action ? tone(r.cash) : ''}>{r.action ? signedMoney(r.cash) : '–'}</td><td>{money(r.fees, 2)}</td>
                <td className={tone(r.result ?? 0)}>{r.result === null ? '–' : signedMoney(r.result)}</td>
                <td><b className={STATES[r.status]?.[1]}>{titleCase(STATES[r.status]?.[0] ?? r.status)}</b></td><td>{SOURCE[r.source]}{r.confirmed && r.source !== 'ibkr' ? ', IBKR' : ''}</td><td className="wide">{r.note}</td>
              </tr>
            ))}
          </Table>
        ) : <p>No trades yet. Drop a picture above, fill one in by hand, or send an order from the <Link to="/calculator">Calculator</Link>.</p>}
        <p className="muted">Trades from TWS arrive by themselves while nalpha-live.bat runs. TWS shows only the trades of the same day, so run it at least once on every day that you trade. Choose a time to add a note. A trade from two sources is counted once.</p>
      </Card>
    </div>
  )
}
