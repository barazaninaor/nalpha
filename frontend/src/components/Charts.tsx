import { useEffect, useRef, useState } from 'react'
import {
  CandlestickSeries, ColorType, createChart, HistogramSeries, LineSeries, LineStyle,
  type IChartApi, type IPriceLine, type ISeriesApi, type MouseEventParams, type Time,
} from 'lightweight-charts'
import { titleCase, tone } from '../format'
import type { ChartData, Picture, Reading } from '../types'

const [UP, DOWN, FAST, SLOW, WHITE] = ['#22c55e', '#ef4444', '#00d2ff', '#fbb315', '#ffffff']
const FIBONACCI: [ratio: number, color: string][] = [[0, '#94a3b8'], [0.236, '#14b8a6'], [0.382, '#22c55e'], [0.5, '#eab308'], [0.618, '#f97316'], [0.786, '#ef4444'], [1, '#94a3b8']]
const VOLUME_DAYS = 20
const GAP = 0.05 // empty space after the last candle, as a share of the visible candles
type Tool = 'line' | 'fibonacci' | null

/** The newest `count` candles, with the gap before the prices on the right. */
const show = (chart: IChartApi, all: number, count: number) => {
  const seen = Math.min(count, all)
  chart.timeScale().setVisibleLogicalRange({ from: all - seen - 0.5, to: all - 0.5 + Math.max(3, seen * GAP) })
}

/** Works like the chart of the owner's Proofit site: drag, zoom with the wheel, stretch an axis, and draw. */
const Candles = ({ name, picture, first }: { name: string; picture: Picture; first: number }) => {
  const box = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const priceRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const drawn = useRef<{ lines: IPriceLine[]; fibonacci: IPriceLine[] }>({ lines: [], fibonacci: [] })
  const toolRef = useRef<Tool>(null)
  const start = useRef<number | null>(null) // the first point of a Fibonacci drawing
  const [tool, setTool] = useState<Tool>(null)
  const [whole, setWhole] = useState(false)
  const [levels, setLevels] = useState(true)
  const [count, setCount] = useState(0)
  const [status, setStatus] = useState('')
  const total = picture.candles.length

  useEffect(() => {
    if (!box.current) return
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: '#0d1117' }, textColor: '#b1bac4', fontSize: 11 },
      grid: { vertLines: { color: '#1a2029' }, horzLines: { color: '#1a2029' } },
      rightPriceScale: { borderColor: '#30363d', scaleMargins: { top: 0.08, bottom: 0.25 } },
      timeScale: { borderColor: '#30363d', minBarSpacing: 0.05 },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { axisPressedMouseMove: true, mouseWheel: true, pinch: true },
      crosshair: { vertLine: { color: '#00a3cc' }, horzLine: { color: '#00a3cc' } },
    })
    const { candles, sma50, sma200 } = picture
    const price = chart.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, borderUpColor: UP, borderDownColor: DOWN })
    price.setData(candles.map(([time, open, high, low, close]) => ({ time: time as Time, open, high, low, close })))
    const line = { lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false } as const
    for (const [values, color] of [[sma50, FAST], [sma200, SLOW]] as const)
      chart.addSeries(LineSeries, { ...line, color })
        .setData(candles.flatMap(([time], i) => (values[i] === null ? [] : [{ time: time as Time, value: values[i] }])))
    chart.addSeries(HistogramSeries, { priceScaleId: 'volume', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
      .setData(candles.map(([time, open, , , close, volume]) => ({ time: time as Time, value: volume, color: `${close >= open ? UP : DOWN}73` })))
    let sum = 0
    chart.addSeries(LineSeries, { ...line, priceScaleId: 'volume', color: '#8b949e' }).setData(candles.flatMap(([time, , , , , volume], i) => {
      sum += volume - (i >= VOLUME_DAYS ? candles[i - VOLUME_DAYS][5] : 0)
      return i >= VOLUME_DAYS - 1 ? [{ time: time as Time, value: sum / VOLUME_DAYS }] : []
    }))
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })

    const click = ({ point }: MouseEventParams<Time>) => {
      const value = point && price.coordinateToPrice(point.y)
      if (!toolRef.current || value == null) return
      const at = (level: number, color: string, title: string, dashed: boolean) => price.createPriceLine({
        price: level, color, title, lineWidth: dashed ? 1 : 2, lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid, axisLabelVisible: true })
      const mine = drawn.current
      if (toolRef.current === 'line') {
        mine.lines.push(at(value, WHITE, '', false))
        setStatus(`Line added at ${value.toFixed(2)}. Click again to add another.`)
      } else if (start.current === null) {
        start.current = value
        return setStatus('Now click the second swing point.')
      } else if (value === start.current) {
        return setStatus('Choose two different prices.')
      } else {
        const [low, high] = [Math.min(start.current, value), Math.max(start.current, value)]
        mine.fibonacci.forEach((old) => price.removePriceLine(old))
        mine.fibonacci = FIBONACCI.map(([ratio, color]) => at(high - (high - low) * ratio, color, `${Number((ratio * 100).toFixed(1))}%`, true))
        start.current = toolRef.current = null
        setTool(null)
        setStatus('Fibonacci levels drawn.')
      }
      setCount(mine.lines.length + mine.fibonacci.length)
    }
    chart.subscribeClick(click)
    show(chart, candles.length, first)
    chartRef.current = chart
    priceRef.current = price
    return () => {
      chartRef.current = priceRef.current = null
      drawn.current = { lines: [], fibonacci: [] }
      chart.remove()
    }
  }, [picture, first])

  useEffect(() => {
    const price = priceRef.current
    if (!price || !levels) return
    const lines = picture.levels.map(([side, level]) => price.createPriceLine({
      price: level, color: side === 'Support' ? UP : DOWN, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: true }))
    return () => { if (priceRef.current === price) lines.forEach((l) => price.removePriceLine(l)) }
  }, [picture, first, levels])

  const choose = (next: Tool, text: string) => {
    toolRef.current = tool === next ? null : next
    start.current = null
    setTool(toolRef.current)
    setStatus(tool === next ? '' : text)
  }
  const clear = () => {
    const { lines, fibonacci } = drawn.current
    for (const l of [...lines, ...fibonacci]) priceRef.current?.removePriceLine(l)
    drawn.current = { lines: [], fibonacci: [] }
    setCount(0)
    setStatus('')
  }
  return (
    <figure className="candles">
      <figcaption>{name}</figcaption>
      <div className="chips tools">
        <button className={`chip ${whole ? 'on' : ''}`} aria-pressed={whole} onClick={() => {
          if (chartRef.current) show(chartRef.current, total, whole ? first : total)
          setWhole(!whole)
        }}>All History</button>
        <button className={`chip ${levels ? 'on' : ''}`} aria-pressed={levels} onClick={() => setLevels(!levels)}>Levels</button>
        <button className={`chip ${tool === 'fibonacci' ? 'on' : ''}`} aria-pressed={tool === 'fibonacci'} onClick={() => choose('fibonacci', 'Click the first swing point.')}>Draw Fibonacci</button>
        <button className={`chip ${tool === 'line' ? 'on' : ''}`} aria-pressed={tool === 'line'} onClick={() => choose('line', 'Click the chart to add a line.')}>Draw Line</button>
        <button className="chip" disabled={!count} onClick={clear}>Clear Drawings</button>
      </div>
      <div ref={box} className={`canvas${tool ? ' drawing' : ''}`} role="img" aria-label={`${name} candles with averages, levels and volume`} />
      <p className="muted" role="status">{status}</p>
    </figure>
  )
}

const Signals = ({ title, score, items }: { title: string; score: number; items: Reading['signals'] }) => (
  <div>
    <h3>{title} <span className={tone(score)}>{score > 0 ? '+' : ''}{score}</span></h3>
    <ul className="signals">{items.map((s) => (
      <li key={s.name}><b className={tone(s.value)}>{s.value > 0 ? '▲' : s.value < 0 ? '▼' : '■'}</b><span><strong>{titleCase(s.name)}</strong> {s.note}</span></li>
    ))}</ul>
  </div>
)

export const Charts = ({ data }: { data: ChartData }) => (
  <>
    <div className="pair"><Candles name="Weekly" picture={data.weekly} first={104} /><Candles name="Daily" picture={data.daily} first={130} /></div>
    <p className="legend"><i style={{ background: FAST }} /> 50-candle average <i style={{ background: SLOW }} /> 200-candle average. Dotted lines are support (green) and resistance (red). Drag to move, use the wheel to zoom, and drag an axis to stretch it. Completed candles only.</p>
  </>
)

export const Direction = ({ reading, cash }: { reading: Reading | null; cash: string }) => reading ? (
  <>
    <p className={`direction ${tone(reading.lean)}`}>{titleCase(reading.verdict)}</p>
    <div className="pair">
      <Signals title="Swing Course" score={reading.swing} items={reading.signals} />
      <Signals title="ChartSchool Tools" score={reading.chart} items={reading.families} />
    </div>
    <p>
      {reading.lean === 0 ? 'The chart gives no clear side. A neutral strategy fits better than a guess, and staying in cash is also a decision.'
        : `The chart leans ${reading.lean > 0 ? 'up' : 'down'}. Keep part of the portfolio in cash also when the signs agree.`}{' '}{cash}{' '}
      A normal day moves about {reading.atr_pct}%. The last day had {reading.relative_volume} times the usual volume.
    </p>
    <p className="muted">Scores go from -100 to +100. They describe the chart as it is now. In our backtests neither source forecast direction reliably, so do not treat this as a prediction.</p>
  </>
) : <p>There are not enough candles to read a direction.</p>
