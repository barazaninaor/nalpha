import { clearOf, daysTo, lean, structure } from './screener'
import type { ScreenerRow } from './types'

type Answer = { ok: boolean | null; text: string }
export type Step = { id: string; title: string; ask: string; know: string[]; check?: (row: ScreenerRow) => Answer; size?: boolean }
export type Track = { id: string; name: string; use: string; perSymbol: boolean; steps: Step[] }

const unknown = (text: string): Answer => ({ ok: null, text })
const event = (name: string, day: string | null): string => {
  const left = daysTo(day)
  return left === null || left < 0 ? `no ${name} date known` : `${name} in ${left} days`
}

/** The three course tracks as working checklists, in our own words. Rules of thumb, not promises. */
export const TRACKS: Track[] = [
  {
    id: 'basics', name: 'Track 1: Understand the Trade', perSymbol: true,
    use: 'Before any order. If one answer is missing, do not open the trade yet.',
    steps: [
      { id: 'contract', title: 'Name every leg', ask: 'Can you say what each option gives you or obliges you to do?',
        know: ['One contract covers 100 shares, so a price of $1.20 means $120.',
          'Buying a call or put is a right with a known cost. Selling one is an obligation, paid for with a premium.',
          'A spread sells one option and buys another further away. The bought one limits the loss.'] },
      { id: 'moneyness', title: 'Place the strikes', ask: 'Is each strike in, at, or out of the money?',
        know: ['A call is in the money when the price is above its strike. A put, when the price is below it.',
          'Out-of-the-money options consist of time value only. That is what a seller hopes will melt away.'] },
      { id: 'payoff', title: 'Know the three numbers', ask: 'What are the maximum profit, the maximum loss and the break-even price?',
        know: ['Credit spread: the most you earn is the credit. The most you lose is the width minus the credit.',
          'Bull put break-even: short strike minus the credit. Bear call break-even: short strike plus the credit.'] },
      { id: 'greeks', title: 'Read the Greeks', ask: 'Which move hurts this position most?',
        know: ['Delta: the effect of a $1 move. It is also a rough chance of ending in the money.',
          'Theta: what one day passing is worth. It works for a seller.',
          'Vega: the effect of IV. A seller loses when IV rises.',
          'Gamma: how fast delta changes. It grows near expiration, so late losses come quickly.'] },
      { id: 'edge', title: 'Find the edge', ask: 'Are you paid for a risk, or only guessing a direction?',
        know: ['Over time options tend to price a larger move than the one that happens. Selling them earns that gap, on average.',
          'It is not free money. Many small wins pay for a few larger losses, so size decides if you survive them.'] },
      { id: 'assignment', title: 'Prepare for assignment', ask: 'What will you do if a short option ends in the money?',
        know: ['Options on stocks and ETFs can be assigned early, mostly short calls just before the ex-dividend day.',
          'SPX and XSP settle in cash and cannot be assigned early.',
          'Closing before expiration avoids most surprises.'] },
    ],
  },
  {
    id: 'entry', name: 'Track 2: Seven-Step Entry', perSymbol: true,
    use: 'In this order. When a step fails, leave the symbol and take the next one.',
    steps: [
      { id: 'fit', title: 'Portfolio fit', ask: 'Does it balance what you already hold?',
        know: ['Count your bullish, bearish and neutral trades. Add the side that is missing.',
          'Prefer a group you do not hold yet. Ten technology trades are close to one large trade.',
          'Beta shows how strongly the symbol follows the market. Use it to compare positions.'],
        check: (r) => unknown(`Group: ${r.group.replaceAll('_', ' ')}. Beta: ${r.beta?.toFixed(2) ?? 'unknown'}.`) },
      { id: 'liquidity', title: 'Great liquidity', ask: 'Can you get in and out cheaply?',
        know: ['The gap between bid and ask is a cost you pay twice.',
          'Bars join two things: a narrow gap, and many open contracts. The weaker of the two decides.',
          'Send limit orders near the middle price, never market orders.'],
        check: (r) => r.liquidity === null ? unknown('Not measured yet.')
          : { ok: r.liquidity >= 3, text: `${r.liquidity} of 5 bars. Typical spread ${r.spread_pct}%.` } },
      { id: 'iv_rank', title: 'IV Rank', ask: 'Are the options expensive for this symbol?',
        know: ['IV Rank places today between the lowest and highest IV of the past year. IV alone cannot be compared between symbols.',
          'Above 50 favours selling options. Below 50 there is little to sell.'],
        check: (r) => r.iv_rank === null ? unknown('No IV Rank yet. It needs IV history from IBKR.')
          : { ok: r.iv_rank >= 50, text: `IV Rank ${r.iv_rank}, IV ${r.iv}%.` } },
      { id: 'strategy', title: 'Strategy', ask: 'Does the structure match IV Rank and your view?',
        know: ['High IV Rank: bull put if you lean up, bear call if you lean down, iron condor if neither.',
          'Low IV Rank: the course uses small debit spreads and calendars, mostly as a hedge. Waiting is also a choice.',
          'The course also sells straddles and strangles. Their loss has no limit, so they are left out here.'],
        check: (r) => {
          const name = structure(r)
          return unknown(name ? `The chart leans ${lean(r)}. The course matches this with: ${name}.` : 'Not enough data to match a structure.')
        } },
      { id: 'strikes', title: 'Strikes and month', ask: 'Is the chance of success the one you want?',
        know: ['Pick the short strike by delta: 30 delta is about a 70% chance to end out of the money, 16 delta about 84%.',
          'A higher chance brings a smaller credit. Neither is better by itself.',
          'Selling: about 30 to 45 days to expiration. Buying: about 60 to 90 days.'] },
      { id: 'size', title: 'Position size', ask: 'Can you lose all of it and carry on?', size: true,
        know: ['Risk 1% to 3% of the account on one trade while you learn, and never more than 5%.',
          'Keep 40% to 50% of the account in cash.', 'If one contract is already too large, take narrower strikes or skip the trade.'] },
      { id: 'future', title: 'Future moves', ask: 'Is an event waiting before expiration?',
        know: ['Earnings can move a stock further than the options implied. Enter only if that is the plan.',
          'A short call that is in the money near an ex-dividend day may be assigned.',
          'Know the dates of Fed meetings and inflation reports. There is no need to follow every headline.'],
        check: (r) => ({ ok: r.kind === 'stock' && !r.earnings ? null : clearOf(r.earnings),
          text: `${event('earnings', r.earnings)}, ${event('ex-dividend', r.ex_dividend)}.`.replace(/^./, (c) => c.toUpperCase()) }) },
    ],
  },
  {
    id: 'manage', name: 'Track 3: Manage and Exit', perSymbol: false,
    use: 'Once a day, for all open positions. It should take 15 to 20 minutes.',
    steps: [
      { id: 'open', title: 'Before the open', ask: 'Where is the market likely to open, and does it matter to you?',
        know: ['Look at index futures and the main headlines. Look for reasons, not for predictions.',
          'If an ordinary market move would hurt you badly, the portfolio leans too far to one side.'] },
      { id: 'targets', title: 'Profit targets', ask: 'Did a position reach its target?',
        know: ['The course closes credit spreads, debit spreads and iron condors at 50% of the maximum profit, and iron butterflies and calendars at 25%.',
          'Place the closing order right after the entry, so no decision is needed later.',
          'Nalpha\'s own backtests did not agree: early profit taking lowered the result. It does win more often and shortens the trade.'] },
      { id: 'tested', title: 'Tested side', ask: 'Did the price reach a short strike?',
        know: ['Set an alert when the short strike doubles its delta from the entry, for example from 16 to 32.',
          'An alert is a reason to look, not a reason to act at once.'] },
      { id: 'adjust', title: 'Adjust or leave', ask: 'Does the change lower the risk?',
        know: ['Never add risk to repair a losing trade.',
          'Rolling to a later month is worth it only for a net credit, and if you would open the new trade today.',
          'Debit spreads are usually left alone. They were small, and the loss is already limited.'] },
      { id: 'expiration', title: 'Expiration week', ask: 'Is anything still open with a few days left?',
        know: ['Close or roll whatever is near a short strike. Gamma is highest now.',
          'Close cheap short options too. The last few dollars are not worth the overnight risk.',
          'Check ex-dividend days for every short call.'] },
      { id: 'review', title: 'End of day', ask: 'Did you follow your own rules?',
        know: ['Write down each entry and exit with its reason. Judge the decision, not only the result.',
          'Count results over dozens of trades. A few trades prove nothing.'] },
    ],
  },
]
