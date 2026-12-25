import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { shortDate, signedPercent } from '../format'
import type { CurvePoint } from '../types'

export const EquityChart = ({ data, name = 'Nalpha' }: { data: CurvePoint[]; name?: string }) => (
  <div className="chart">
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#30363d" vertical={false} />
        <XAxis dataKey="day" tickFormatter={shortDate} minTickGap={60} stroke="#b1bac4" fontSize={12} tickLine={false} />
        <YAxis tickFormatter={(v: number) => `${v}%`} stroke="#b1bac4" fontSize={12} width={52} tickLine={false} axisLine={false} />
        <Tooltip
          labelFormatter={(day) => shortDate(String(day))}
          formatter={(value) => signedPercent(Number(value), 2)}
          contentStyle={{ background: '#161b22', border: '1px solid #30363d', borderRadius: 8 }}
        />
        <Legend />
        <Line name={name} dataKey="nalpha" stroke="#58a6ff" strokeWidth={2} dot={data.length < 3} isAnimationActive={false} />
        <Line name="S&P 500 (SPY)" dataKey="spy" stroke="#c9d1d9" strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  </div>
)
