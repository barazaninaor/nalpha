import { useRef, useState } from 'react'
import { request } from '../api'
import { dateTime, money, shortDate, titleCase } from '../format'
import { ACTIVE, useOrders, type IbkrState, type Order } from '../ibkr'
import { STRATEGIES, type Leg, type StrategyId } from '../trade'
import { Table } from './ui'

const STATUS: Record<string, [name: string, tone: string]> = {
  waiting: ['Waiting for TWS', ''], sending: ['Sending', ''], working: ['Working in TWS', 'accent'], filled: ['Filled', 'up'],
  cancelled: ['Cancelled', ''], refused: ['Refused', 'down'], expired: ['Not sent', 'down'], unknown: ['Check in TWS', 'down'],
}
const legsText = (legs: { right: string; side: number; strike: number }[]) =>
  legs.map((l) => `${l.side > 0 ? 'Buy' : 'Sell'} ${l.strike}${l.right}`).join(', ')
const priceText = (value: number) => `${value >= 0 ? 'Receive' : 'Pay'} ${Math.abs(value).toFixed(2)}`

const List = ({ orders, reload }: { orders: Order[]; reload: () => void }) => {
  const [error, setError] = useState('')
  const cancel = (id: string) => request(`/ibkr/orders/${id}/cancel`, {}).then(() => setError('')).catch((e: Error) => setError(e.message)).finally(reload)
  return (
    <>
      <Table head={['Sent', 'Trade', 'Expiration', 'Contracts', 'Limit', 'Status']} values={orders.map((o) => [o.created_at, o.symbol, o.expiration, o.contracts, o.limit, o.status])}>
        {orders.map((o) => (
          <tr key={o.id}>
            <th scope="row">{dateTime(o.created_at)}</th>
            <td>{o.symbol} {titleCase(STRATEGIES[o.strategy as StrategyId]?.name ?? o.strategy)}: {legsText(o.legs)}</td>
            <td>{shortDate(o.expiration)}</td><td>{o.filled} of {o.contracts}</td>
            <td>{priceText(o.limit)}</td>
            <td className="wide"><b className={STATUS[o.status]?.[1]}>{STATUS[o.status]?.[0] ?? o.status}</b>
              {o.price !== null && ` at ${Math.abs(o.price).toFixed(2)}`} {o.message}{' '}
              {ACTIVE.includes(o.status) && (o.cancel ? 'Cancelling.' : <button className="link" onClick={() => cancel(o.id)}>Cancel Order</button>)}</td>
          </tr>
        ))}
      </Table>
      {error && <p className="down" role="alert">{error}</p>}
    </>
  )
}

/** Two steps: a summary first, and only then the button that sends. */
export const Orders = ({ symbol, strategy, expiration, legs, net, loss, most, open, warnings, state, asked }: {
  symbol: string; strategy: StrategyId; expiration: string; legs: Leg[]; net: number; loss: number; most: number; open: boolean; warnings: string[]; state: IbkrState | undefined
  asked: { contracts?: number; limit?: number; review: boolean }
}) => {
  const { data: orders, reload } = useOrders()
  const [contracts, setContracts] = useState(asked.contracts ?? 1)
  const [typed, setTyped] = useState(asked.limit)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false) // a second click can come before the button is drawn as disabled
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const sells = net >= 0
  const limit = typed ?? Math.round(Math.abs(net)) / 100
  const signed = sells ? limit : -limit
  // The loss at this limit price, which can differ from the price in the calculation.
  const risk = (loss + net - signed * 100) * contracts
  const ready = Boolean(state?.connected && state.orders && state.account?.paper)
  const text = `${contracts} × ${symbol} ${titleCase(STRATEGIES[strategy].name)}, ${shortDate(expiration)}: ${legsText(legs)}`
  const summary = `${text}. ${sells ? 'Receive at least' : 'Pay at most'} ${limit.toFixed(2)} a share, ${money(limit * 100 * contracts)} in all.`
  const draft = () => ({ id: crypto.randomUUID(), limit: signed, contracts, text: summary, body: {
      symbol, strategy, expiration, contracts, limit: signed, legs: legs.map(({ right, side, strike }) => ({ right, side, strike })),
  } })
  // A complete order in a picture shows its summary at once. Sending always needs the owner's click on it.
  const [ticket, setTicket] = useState(() => (asked.review && limit > 0 ? draft() : null))
  const review = () => {
    setNote(null)
    setTicket(draft())
  }
  const stale = ticket !== null && ticket.text !== summary
  const send = async () => {
    if (!ticket || stale || sending.current) return
    sending.current = true
    setBusy(true)
    try {
      await request(`/ibkr/orders/${ticket.id}`, ticket.body)
      setNote({ ok: true, text: 'The order was passed to TWS. Its status is below.' })
      setTicket(null)
    } catch (error) {
      setNote({ ok: false, text: (error as Error).message }) // the same ticket can be sent again without doubling it
    } finally {
      sending.current = false
      setBusy(false)
      reload()
    }
  }
  return (
    <div className="order">
      <div className="filters">
        <label>Contracts<input type="number" min="1" max="100" step="1" value={contracts} onChange={(e) => setContracts(Math.max(1, Math.min(100, Math.floor(Number(e.target.value)))))} /></label>
        <label>{sells ? 'Receive at Least ($ a Share)' : 'Pay at Most ($ a Share)'}
          <input type="number" min="0" step="0.01" value={limit} onChange={(e) => setTyped(e.target.value === '' ? undefined : Number(e.target.value))} /></label>
      </div>
      {!ticket || stale ? <><p>{summary} Maximum loss about {money(risk)}.</p><button className="button" disabled={!ready || limit <= 0} onClick={review}>Approve Order</button></> : (
        <div className="verdict mixed">
          <h2>Send This Order?</h2>
          <p>{ticket.text} Maximum loss about {money(risk)}, before fees. Limit order, valid until the end of the trading day.</p>
          {contracts > most && <p><b>This is above your own limit of {most} contract{most === 1 ? '' : 's'}.</b></p>}
          {warnings.map((w) => <p key={w}><b>{w}</b></p>)}
          {!open && <p>The market looks closed. TWS keeps the order for the next trading day.</p>}
          <div className="actions left">
            <button className="button" disabled={busy || !ready} onClick={send}>{busy ? 'Sending' : 'Approve and Send to Demo Account'}</button>
            <button className="button plain" disabled={busy} onClick={() => setTicket(null)}>Back</button>
          </div>
        </div>
      )}
      {!ready && <p>{state?.connected ? 'TWS is open, but not with the demo account that Nalpha may use.' : 'Orders need TWS open on your computer, with nalpha-live.bat running.'}</p>}
      {note && <p className={note.ok ? 'up' : 'down'} role="status">{note.text}</p>}
      {orders && orders.length > 0 && <List orders={orders} reload={reload} />}
    </div>
  )
}
