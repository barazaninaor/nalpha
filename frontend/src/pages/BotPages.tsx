import type { ComponentType } from 'react'
import { NavLink, useParams } from 'react-router-dom'
import { useApi } from '../api'
import { NalphaPortfolio } from '../components/NalphaPortfolio'
import { TrialCard } from '../components/TrialCard'
import { Badge, Card, Loading, Table, Title } from '../components/ui'
import { dateTime, label, money, signedMoney, titleCase, tone } from '../format'
import type { BotOrder, BotRun } from '../types'

const legsOf = (o: BotOrder) => (o.legs ?? []).map((l) => `${l.quantity > 0 ? 'Buy' : 'Sell'} ${l.strike}${l.right}`).join(', ')

const NalphaTransactions = () => {
  const { data, error, slow } = useApi<BotOrder[]>('/orders')
  if (!data) return <Loading slow={slow} error={error} />
  // Contracts of a fund order are shares, and its price is for one share.
  const total = (o: BotOrder) => o.net * o.contracts * (o.legs?.length ? 100 : 1)
  return (
    <Card title="Transactions">
      {data.length ? (
        <Table head={['Time', 'Symbol', 'Action', 'Trade', 'Contracts or shares', 'Price', 'Money', 'Fees', 'Status', 'Reason']} sortBy={0}
          values={data.map((o) => [o.created_at, o.symbol, o.kind, legsOf(o), o.contracts, o.net, total(o), o.commission, o.status, o.note])}>
          {data.map((o) => (
            <tr key={o.id}>
              <th scope="row">{dateTime(o.created_at)}</th><td>{o.symbol}</td><td><Badge>{label(o.kind)}</Badge></td>
              <td>{legsOf(o) || 'Fund'}</td><td>{o.contracts}</td><td>{o.net.toFixed(2)}</td>
              <td className={tone(total(o))}>{signedMoney(total(o))}</td><td>{money(o.commission, 2)}</td><td>{label(o.status)}</td><td className="wide">{o.note}</td>
            </tr>
          ))}
        </Table>
      ) : <p>The bot has not traded yet.</p>}
    </Card>
  )
}

const Sandwich = ({ rows }: { rows: 'open' | 'all' }) => {
  const { data } = useApi<BotRun[]>('/bots')
  return <TrialCard rows={rows} backtest={data?.find((b) => b.name === '1:45pm Sandwich, filtered')} />
}

/** Another bot needs only one more line here to get its own portfolio and transactions. */
const BOTS: { id: string; name: string; portfolio: ComponentType; transactions: ComponentType }[] = [
  { id: 'nalpha', name: 'Nalpha', portfolio: NalphaPortfolio, transactions: NalphaTransactions },
  { id: 'sandwich', name: 'Sandwich trial', portfolio: () => <Sandwich rows="open" />, transactions: () => <Sandwich rows="all" /> },
]

export const BotPage = ({ page }: { page: 'portfolio' | 'transactions' }) => {
  const { bot } = useParams()
  const chosen = BOTS.find((b) => b.id === bot) ?? BOTS[0]
  const Content = chosen[page]
  return (
    <>
      <Title note="Virtual money, kept apart from your own account.">Bot {titleCase(page)}</Title>
      <nav className="chips" aria-label="Bots">
        {BOTS.map((b) => <NavLink key={b.id} className={`chip ${b.id === chosen.id ? 'on' : ''}`} to={`/bots/${page}/${b.id}`}>{titleCase(b.name)}</NavLink>)}
      </nav>
      <Content />
    </>
  )
}
