import { lazy, Suspense, useEffect, useRef } from 'react'
import type { ScreenerRow } from '../types'

const TradeCalculator = lazy(() => import('./TradeCalculator').then((m) => ({ default: m.TradeCalculator })))

/** The Calculator above the page. Escape or the button closes it. A click outside does not, so typed numbers are safe. */
export const CalculatorWindow = ({ row, onClose }: { row: ScreenerRow; onClose: () => void }) => {
  const box = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    box.current?.showModal()
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = '' }
  }, [])
  return (
    <dialog ref={box} className="window" aria-label={`Calculator for ${row.symbol}`} onClose={onClose}>
      <header><h2>{row.symbol} <span>{row.name}</span></h2><button className="chip" onClick={() => box.current?.close()}>Close</button></header>
      <div className="window-body"><Suspense fallback={<p>Loading</p>}><TradeCalculator symbol={row.symbol} row={row} /></Suspense></div>
    </dialog>
  )
}
