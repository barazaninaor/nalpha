import { Link } from 'react-router-dom'
import { useApi } from '../api'
import { Attention, OwnerStats, Source } from '../components/Owner'
import { Card, Loading, Table, Title } from '../components/ui'
import { Reached } from '../components/Watchlists'
import { dateTime, label, shortDate, signedMoney, titleCase, tone } from '../format'
import { strategyName, useOwner } from '../owner'
import { isIdea, lean } from '../screener'
import type { ScreenerData, Transaction } from '../types'

const Ideas = () => {
  const { data } = useApi<ScreenerData>('/screener')
  if (!data) return <Card title="Symbols to check"><p>Loading.</p></Card>
  const ideas = data.rows.filter(isIdea).sort((a, b) => (b.iv_rank ?? 0) - (a.iv_rank ?? 0)).slice(0, 8)
  return (
    <Card title="Symbols to check">
      {ideas.length ? (
        <Table head={['Symbol', 'IV Rank', 'Liquidity', 'Chart', 'Earnings']} values={ideas.map((r) => [r.symbol, r.iv_rank, r.liquidity, lean(r), r.earnings])}>
          {ideas.map((r) => <tr key={r.symbol}><th scope="row"><Link to={`/calculator?symbol=${r.symbol}`}>{r.symbol}</Link></th><td>{r.iv_rank}</td><td>{r.liquidity} of 5</td><td>{titleCase(lean(r) ?? '–')}</td><td>{r.earnings ? shortDate(r.earnings) : '–'}</td></tr>)}
        </Table>
      ) : <p>No symbol passes the first filters now.</p>}
      <p className="muted">These passed the filters of the <Link to="/screener">Screener</Link>, highest IV Rank first. Check each one in the Calculator. This is not advice.</p>
    </Card>
  )
}

const Latest = () => {
  const { data } = useApi<Transaction[]>('/owner/transactions')
  return (
    <Card title="Latest transactions">
      {data?.length ? (
        <Table head={['Time', 'Trade', 'Action', 'Money']} values={data.slice(0, 8).map((r) => [r.at, r.symbol, r.action || r.status, r.cash])}>
          {data.slice(0, 8).map((r) => <tr key={r.id}><th scope="row">{dateTime(r.at)}</th><td>{r.symbol} {strategyName(r.strategy)}</td><td>{label(r.action || r.status)}</td><td className={r.action ? tone(r.cash) : ''}>{r.action ? signedMoney(r.cash) : '–'}</td></tr>)}
        </Table>
      ) : <p>{data ? 'No trades yet.' : 'Loading.'}</p>}
      <p><Link to="/transactions">Open Transactions</Link></p>
    </Card>
  )
}

/** The owner's day on one page. The bot has its own dashboard. */
export const Dashboard = () => {
  const { data, error, slow } = useOwner()
  if (!data) return <Loading slow={slow} error={error} />
  return (
    <div className="own">
      <Title note={<Source data={data} />}>Dashboard</Title>
      <OwnerStats data={data} />
      <Attention data={data} />
      <Reached />
      <div className="grid two"><Ideas /><Latest /></div>
    </div>
  )
}
