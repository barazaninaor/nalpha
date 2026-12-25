import { useState } from 'react'
import { Link } from 'react-router-dom'
import { request, useApi } from '../api'
import { EquityChart } from '../components/EquityChart'
import { Badge, Card, Loading, Meter, Stat, Title } from '../components/ui'
import { dateTime, money, percent, signedMoney, signedPercent, tone } from '../format'
import type { DashboardData } from '../types'

export const BotDashboard = () => {
  const { data, error, slow, reload } = useApi<DashboardData>('/dashboard')
  const [message, setMessage] = useState('')
  if (!data) return <Loading slow={slow} error={error} />

  const act = async (path: string, body: unknown, done: string) => {
    try {
      await request(path, body)
      setMessage(done)
      reload()
    } catch (reason) {
      setMessage((reason as Error).message)
    }
  }
  const cycle = data.last_cycle
  return (
    <>
      <Title note={cycle
        ? <>Last run {dateTime(cycle.started_at)} <Badge tone={cycle.status === 'failed' ? 'down' : ''}>{cycle.status}</Badge></>
        : 'The first run has not happened yet'}>Nalpha Bot</Title>

      {data.halted && <div className="card notice">New trades are halted. Open positions are still managed.</div>}

      <div className="grid four">
        <Stat name="Portfolio value" value={money(data.equity)} note={`Started at ${money(data.starting_cash)}`} />
        <Stat name="Total return" value={signedPercent(data.return_pct, 2)} tone={tone(data.return_pct)}
          note={`${percent(data.drawdown_pct)} below the peak`} />
        <Stat name="Open positions" value={data.open_positions} note={<Link to="/bots/portfolio/nalpha">View Portfolio</Link>} />
        <Stat name="Earned per day from time" value={signedMoney(data.theta)} tone={tone(data.theta)}
          note={`${signedMoney(data.vega)} per volatility point`} />
      </div>

      <Card title="Return since the start">
        {data.curve.length ? <EquityChart data={data.curve} /> : <p className="muted">The chart starts after the first run in market hours.</p>}
      </Card>

      <div className="grid two">
        <Card title="Risk limits">
          <Meter name="Capital at risk" used={data.risk_pct} limit={data.limits.max_total_risk_pct}
            text={`${percent(data.risk_pct)} of ${data.limits.max_total_risk_pct}%`} />
          <Meter name="Market exposure (beta-weighted delta)" used={data.delta_pct} limit={data.limits.max_beta_delta_pct}
            text={`${signedPercent(data.delta_pct)} of ±${data.limits.max_beta_delta_pct}%`} />
          <Meter name="Drawdown until new trades stop" used={data.drawdown_pct} limit={data.limits.max_drawdown_pct}
            text={`${percent(data.drawdown_pct)} of ${data.limits.max_drawdown_pct}%`} />
        </Card>
        <Card title="Controls">
          {cycle?.summary.opened !== undefined && (
            <p>Last run: {cycle.summary.opened} opened, {cycle.summary.closed} closed, {cycle.summary.rolled} rolled,{' '}
              {cycle.summary.vetoed} vetoed. <Link to="/agents">See why</Link></p>
          )}
          <div className="actions left">
            <button className="button" onClick={() => act('/cycles', {}, 'Run started. It takes a few minutes. Reload to see the result.')}>Run Now</button>
            <button className="button plain" onClick={() => act('/halt', { halted: !data.halted }, data.halted ? 'Trading resumed.' : 'New trades halted.')}>
              {data.halted ? 'Resume Trading' : 'Halt New Trades'}
            </button>
          </div>
          {message && <p role="status" className="muted">{message}</p>}
        </Card>
      </div>
    </>
  )
}
