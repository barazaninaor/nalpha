import { useRef, useState } from 'react'
import { request } from '../api'
import { dateTime, money, shortDate } from '../format'
import { ACTIVE, ordersChanged, useOrders, type IbkrState } from '../ibkr'
import { legsText, priceText, STATUS, strategyName } from '../owner'
import type { Right } from '../trade'
import { Card, Table } from './ui'

/** The newest orders that were sent from this site, with their status in TWS. */
export const OrderList = () => {
  const { data: orders, reload } = useOrders()
  const [error, setError] = useState('')
  const cancel = (id: string) => request(`/ibkr/orders/${id}/cancel`, {}).then(() => setError('')).catch((e: Error) => setError(e.message)).finally(reload)
  if (!orders?.length) return null
  return (
    <Card title="Your orders" className="calc">
      <Table head={['Sent', 'Trade', 'Expiration', 'Contracts', 'Limit', 'Status']} values={orders.map((o) => [o.created_at, o.symbol, o.expiration, o.contracts, o.limit, o.status])}>
        {orders.map((o) => (
          <tr key={o.id}>
            <th scope="row">{dateTime(o.created_at)}</th>
            <td>{o.closing ? 'Close ' : ''}{o.symbol} {strategyName(o.strategy)}: {legsText(o.legs)}</td>
            <td>{shortDate(o.expiration)}</td><td>{o.filled} of {o.contracts}</td>
            <td>{priceText(o.limit)}{o.tif === 'GTC' ? ', GTC' : ''}</td>
            <td className="wide"><b className={STATUS[o.status]?.[1]}>{STATUS[o.status]?.[0] ?? o.status}</b>
              {o.price !== null && ` at ${Math.abs(o.price).toFixed(2)}`} {o.message}{' '}
              {ACTIVE.includes(o.status) && (o.cancel ? 'Cancelling.' : <button className="link" onClick={() => cancel(o.id)}>Cancel Order</button>)}</td>
          </tr>
        ))}
      </Table>
      {error && <p className="down" role="alert">{error}</p>}
    </Card>
  )
}

type Quoted = { bid: number; ask: number } | undefined
const cents = (value: number) => Math.round(value * 100) / 100

/** One bar with the whole order and the button that sends it to TWS. Prices are for one share, received if positive. */
export const Ticket = ({ symbol, strategy, expiration, legs, quotes, net, loss, state, closing = false, contracts: first = 1, most = 100, limit: asked, warnings, note }: {
  symbol: string; strategy: string; expiration: string; legs: { right: Right; side: 1 | -1; strike: number }[]; quotes: Quoted[]; net: number
  loss?: (limit: number) => number; state: IbkrState | undefined; closing?: boolean; contracts?: number; most?: number; limit?: number
  warnings?: (contracts: number) => string[]; note?: string
}) => {
  const [contracts, setContracts] = useState(Math.min(first, most))
  const [typed, setTyped] = useState(asked)
  const [tif, setTif] = useState<'DAY' | 'GTC'>('DAY')
  const [busy, setBusy] = useState(false)
  const [sure, setSure] = useState('') // the order whose warnings were shown
  const [sent, setSent] = useState('') // the order that was passed to TWS. New quotes must not unlock the button
  const [error, setError] = useState('')
  const sending = useRef(false) // a second click can come before the button is drawn as disabled
  const ticket = useRef({ text: '', id: '' }) // the same order keeps its id, so trying again cannot double it
  const receive = net >= 0
  const limit = typed ?? cents(Math.abs(net))
  const signed = receive ? limit : -limit
  const known = quotes.every(Boolean)
  const at = (price: (quote: { bid: number; ask: number }, side: number) => number) =>
    cents(legs.reduce((sum, l, i) => sum - l.side * price(quotes[i]!, l.side), 0) * (receive ? 1 : -1))
  // The market price fills fastest: it buys at the ask and sells at the bid.
  const prices: [string, number, string][] = known ? [
    ['Middle', at((q) => (q.bid + q.ask) / 2), 'Halfway between bid and ask. Better price, may not fill.'],
    ['Market', at((q, side) => (side > 0 ? q.ask : q.bid)), 'Buys at the ask and sells at the bid. Most likely to fill at once.'],
  ] : []
  const ready = Boolean(state?.connected && state.orders && state.account?.paper)
  const summary = `${closing ? 'Close ' : ''}${contracts} × ${symbol} ${strategyName(strategy)}, ${shortDate(expiration)}: ${legsText(legs)}. ${receive ? 'Receive at least' : 'Pay at most'} ${limit.toFixed(2)} a share, ${money(limit * 100 * contracts)} in all${tif === 'GTC' ? ', valid until cancelled' : ', valid today'}.`
  const concerns = warnings?.(contracts) ?? []
  const asking = sure === summary && concerns.length > 0
  const transmit = async () => {
    if (sending.current || sent) return
    if (concerns.length && !asking) return setSure(summary)
    sending.current = true
    setBusy(true)
    setError('')
    if (ticket.current.text !== summary) ticket.current = { text: summary, id: crypto.randomUUID() }
    try {
      await request(`/ibkr/orders/${ticket.current.id}`, { symbol, strategy, expiration, contracts, closing, tif, limit: signed, legs: legs.map(({ right, side, strike }) => ({ right, side, strike })) })
      setSent(summary)
      setSure('')
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      sending.current = false
      setBusy(false)
      ordersChanged()
    }
  }
  const again = () => {
    ticket.current = { text: '', id: '' }
    setSent('')
  }
  return (
    <section className="ticket" aria-label="Order">
      <div className="ticket-fields">
        <label>Contracts<input type="number" min="1" max={most} step="1" value={contracts} onChange={(e) => setContracts(Math.max(1, Math.min(most, Math.floor(Number(e.target.value)))))} /></label>
        <label>{receive ? 'Receive at Least ($)' : 'Pay at Most ($)'}<input type="number" min="0" step="0.01" value={limit} onChange={(e) => setTyped(e.target.value === '' ? undefined : Math.abs(Number(e.target.value)))} /></label>
        {prices.map(([name, price, hint]) => <button key={name} className={`chip ${limit === price ? 'on' : ''}`} title={hint} disabled={price <= 0} onClick={() => setTyped(price)}>{name} {price.toFixed(2)}</button>)}
        <label>Valid<select value={tif} onChange={(e) => setTif(e.target.value as 'DAY' | 'GTC')}><option value="DAY">Today</option><option value="GTC">Until Cancelled</option></select></label>
        {sent ? <button className="button plain" onClick={again}>New Order</button>
          : <button className="button transmit" disabled={busy || !ready || limit <= 0} onClick={transmit}>{busy ? 'Sending' : asking ? 'Transmit Anyway' : 'Transmit'}</button>}
      </div>
      <p>{summary}{loss && <> Maximum loss about <b>{money(loss(signed) * contracts)}</b>, before fees.</>} {note}</p>
      {asking && <p className="down" role="alert"><b>{concerns.join(' ')} Press again to send it.</b></p>}
      {sent && <p className="up" role="status">Sent for the demo account: {sent} Your Orders shows when TWS confirms it.</p>}
      {error && <p className="down" role="alert">{error}</p>}
      {!ready && <p>{state?.connected ? 'TWS is open, but not with the demo account that Nalpha may use.' : 'To transmit, open TWS on your computer and run nalpha-live.bat.'}</p>}
    </section>
  )
}
