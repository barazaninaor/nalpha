import { useApi } from '../api'
import { Card, Loading, Table, Title } from '../components/ui'
import { label } from '../format'

type Config = Record<string, Record<string, unknown>>

const MATRIX = [
  ['70 to 100', 'Short put spread', 'Iron butterfly', 'Short call spread'],
  ['50 to 70', 'Short put spread', 'Iron condor', 'Short call spread'],
  ['Below 50', 'Call debit spread', 'Calendar, below 30 only', 'Put debit spread'],
]

const show = (value: unknown): string =>
  Array.isArray(value) ? value.map(show).join('; ')
    : value && typeof value === 'object' ? Object.entries(value).map(([k, v]) => `${label(k)} ${show(v)}`).join(', ')
      : String(value)

export const Strategy = () => {
  const { data, error, slow } = useApi<Config>('/strategy')
  if (!data) return <Loading slow={slow} error={error} />
  const sections = Object.entries(data).filter(([name, v]) => name !== 'universe' && v && typeof v === 'object')
  return (
    <>
      <Title note="IV Rank picks the row, the forecast picks the column. If nothing qualifies, the system holds cash.">Strategy</Title>
      <Card>
        <Table head={['IV Rank', 'Bullish', 'Neutral', 'Bearish']} values={MATRIX.map((row) => [parseInt(row[0]) || 0, ...row.slice(1)])}>
          {MATRIX.map(([rank, ...cells]) => <tr key={rank}><th scope="row">{rank}</th>{cells.map((c, i) => <td key={i}>{c}</td>)}</tr>)}
        </Table>
      </Card>
      <Card title="What the system leans on">
        <p>Selling premium comes first. Bought trades are allowed when premium is cheap, but together they may risk only a small part of the portfolio (see max bought risk under Risk).</p>
        <p>Every trade has a profit target and a stop loss. The system checks them on each run, about every 30 minutes in market hours. They are not orders waiting at a broker.</p>
      </Card>
      <Card title={`Universe (${Object.keys(data.universe).length} symbols)`}>
        <p className="mono">{Object.keys(data.universe).join('  ')}</p>
      </Card>
      {sections.map(([name, values]) => (
        <Card key={name} title={label(name)}>
          <Table head={['Setting', 'Value']}
            values={Object.entries(values).map(([key, value]) => [label(key), typeof value === 'number' ? value : show(value)])}>
            {Object.entries(values).map(([key, value]) => <tr key={key}><th scope="row">{label(key)}</th><td className="wide">{show(value)}</td></tr>)}
          </Table>
        </Card>
      ))}
    </>
  )
}
