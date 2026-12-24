import { useApi } from '../api'
import { Card, Loading, Table, Title } from '../components/ui'
import { label, titleCase } from '../format'

type Config = Record<string, Record<string, unknown>>

const MATRIX = [
  ['50 to 100', 'Bull put spread', 'Hold cash', 'Bear call spread, only if falling'],
  ['Below 50', 'Hold cash', 'Hold cash', 'Hold cash'],
]

const show = (value: unknown): string =>
  value === null ? 'Off' : Array.isArray(value) ? value.map(show).join('; ')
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
        <p>A base of stocks (SPY), bonds (TLT) and gold (GLD) takes up to 80% of the portfolio. Calmer funds get more, and a fund below its 200-day average is sold. Nothing is borrowed.</p>
        <p>On top of it, only selling premium, on both sides. A bull put earns if the price rises, stands still or falls a little. A bear call earns if it falls, stands still or rises a little.</p>
        <p>A bear call also needs the market and the symbol to be below their 200-day averages. Without this rule bear calls lost money in the backtest.</p>
        <p>The short strike sits near 16 delta, about one expected move away, and the protection is far below or above it, so costs take a smaller share of the premium.</p>
        <p>A trade starts about 25 days before expiration and is held until 5 days before it. A stop loss closes it earlier if half of the maximum loss is reached. There is no early profit taking, because that lowered the result in every backtest. The stop is checked on each run, about every 30 minutes in market hours. It is not an order waiting at a broker.</p>
      </Card>
      <Card title={`Universe (${Object.keys(data.universe).length} symbols)`}>
        <p className="mono">{Object.keys(data.universe).join('  ')}</p>
      </Card>
      {sections.map(([name, values]) => (
        <Card key={name} title={label(name)}>
          <Table head={['Setting', 'Value']}
            values={Object.entries(values).map(([key, value]) => [label(key), typeof value === 'number' ? value : show(value)])}>
            {Object.entries(values).map(([key, value]) => <tr key={key}><th scope="row">{titleCase(label(key))}</th><td className="wide">{show(value)}</td></tr>)}
          </Table>
        </Card>
      ))}
    </>
  )
}
