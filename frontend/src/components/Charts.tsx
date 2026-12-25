import { useEffect, useRef } from 'react'
import { CandlestickSeries, ColorType, createChart, HistogramSeries, LineSeries, LineStyle, type Time } from 'lightweight-charts'
import { titleCase, tone } from '../format'
import type { ChartData, Picture, Reading } from '../types'

const [UP, DOWN, FAST, SLOW] = ['#3fb950', '#f85149', '#58a6ff', '#fbb315']

const Candles = ({ name, picture }: { name: string; picture: Picture }) => {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!box.current) return
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: '#0d1117' }, textColor: '#b1bac4', fontSize: 11 },
      grid: { vertLines: { color: '#1a2029' }, horzLines: { color: '#1a2029' } },
      rightPriceScale: { borderColor: '#30363d', scaleMargins: { top: 0.06, bottom: 0.22 } },
      timeScale: { borderColor: '#30363d' },
      handleScroll: { mouseWheel: false, vertTouchDrag: false }, handleScale: { mouseWheel: false },
    })
    const { candles, sma50, sma200, levels } = picture
    const price = chart.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, borderVisible: false })
    price.setData(candles.map(([time, open, high, low, close]) => ({ time: time as Time, open, high, low, close })))
    for (const [values, color] of [[sma50, FAST], [sma200, SLOW]] as const)
      chart.addSeries(LineSeries, { color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false })
        .setData(candles.flatMap(([time], i) => (values[i] === null ? [] : [{ time: time as Time, value: values[i] }])))
    chart.addSeries(HistogramSeries, { priceScaleId: 'volume', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
      .setData(candles.map(([time, open, , , close, volume]) => ({ time: time as Time, value: volume, color: `${close >= open ? UP : DOWN}70` })))
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    for (const [title, level] of levels)
      price.createPriceLine({ price: level, color: title === 'Support' ? UP : DOWN, lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: true })
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [picture])
  return <figure className="candles"><figcaption>{name}</figcaption><div ref={box} role="img" aria-label={`${name} candles with averages, levels and volume`} /></figure>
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
    <div className="pair"><Candles name="Weekly" picture={data.weekly} /><Candles name="Daily" picture={data.daily} /></div>
    <p className="legend"><i style={{ background: FAST }} /> 50-candle average <i style={{ background: SLOW }} /> 200-candle average. Dotted lines are support (green) and resistance (red). Completed candles only.</p>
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
