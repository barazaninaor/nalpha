import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useApi } from '../api'
import { TradeCalculator } from '../components/TradeCalculator'
import { Card, Loading, Title } from '../components/ui'
import type { ScreenerData } from '../types'

export const Calculator = () => {
  const [params, setParams] = useSearchParams()
  const { data, error, slow } = useApi<ScreenerData>('/screener')
  const [text, setText] = useState('')
  if (!data) return <Loading slow={slow} error={error} />
  const row = data.rows.find((r) => r.symbol === params.get('symbol')?.toUpperCase()) ?? data.rows.find((r) => r.symbol === 'SPY')
  const symbol = row?.symbol ?? 'SPY'
  const choose = (value: string) => {
    setText(value)
    const found = data.rows.find((r) => r.symbol === value.trim().toUpperCase())
    if (found) setParams({ symbol: found.symbol }, { replace: true })
  }
  return (
    <>
      <Title note="See the chart, how large a trade may be, what the chances are, and whether it pays.">Calculator</Title>
      <Card className="calc">
        <div className="filters">
          <label>Symbol
            <input type="search" list="symbols" placeholder={symbol} value={text} onChange={(e) => choose(e.target.value)} onBlur={() => setText('')} />
            <datalist id="symbols">{data.rows.map((r) => <option key={r.symbol} value={r.symbol}>{r.name}</option>)}</datalist>
          </label>
        </div>
      </Card>
      <TradeCalculator key={symbol} symbol={symbol} row={row} />
    </>
  )
}
