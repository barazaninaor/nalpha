import { titleCase } from './format'
import { usePolled } from './ibkr'
import { STRATEGIES, type StrategyId } from './trade'
import type { OwnLeg, OwnPortfolio } from './types'

export const useOwner = () => usePolled<OwnPortfolio>('/owner/portfolio', () => 60_000)

const NAMES: Record<string, string> = { covered_call: 'Covered call', short_call: 'Short call', short_put: 'Short put', shares: 'Shares', custom: 'Custom' }
export const strategyName = (id: string) => titleCase(STRATEGIES[id as StrategyId]?.name ?? NAMES[id] ?? id.replaceAll('_', ' '))
export const legText = ({ right, strike, quantity }: Pick<OwnLeg, 'right' | 'strike' | 'quantity'>) =>
  `${quantity > 0 ? '+' : '−'}${Math.abs(quantity)}${right ? ` ${strike}${right}` : ''}`

export const STATUS: Record<string, [name: string, tone: string]> = {
  waiting: ['Waiting for TWS', ''], sending: ['Sending', ''], working: ['Working in TWS', 'accent'], filled: ['Filled', 'up'],
  cancelled: ['Cancelled', ''], refused: ['Refused', 'down'], expired: ['Not sent', 'down'], unknown: ['Check in TWS', 'down'],
}
export const legsText = (legs: { right: string; side: number; strike: number }[]) =>
  legs.map((l) => `${l.side > 0 ? 'Buy' : 'Sell'} ${l.strike}${l.right}`).join(', ')
export const priceText = (value: number) => `${value >= 0 ? 'Receive' : 'Pay'} ${Math.abs(value).toFixed(2)}`
