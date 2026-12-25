import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { shortDate, signedPercent } from '../format'
import type { CurvePoint } from '../types'

export const EquityChart = ({ data }: { data: CurvePoint[] }) => (
  <div className="chart">
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#34546e" vertical={false} />
        <XAxis dataKey="day" tickFormatter={shortDate} minTickGap={60} stroke="#c6d3df" fontSize={12} tickLine={false} />
        <YAxis tickFormatter={(v: number) => `${v}%`} stroke="#c6d3df" fontSize={12} width={52} tickLine={false} axisLine={false} />
        <Tooltip
          labelFormatter={(day) => shortDate(String(day))}
          formatter={(value) => signedPercent(Number(value), 2)}
          contentStyle={{ background: '#0e2538', border: '1px solid #4f7896', borderRadius: 8 }}
        />
        <Legend />
        <Line name="Nalpha" dataKey="nalpha" stroke="#00d2ff" strokeWidth={2} dot={data.length < 3} isAnimationActive={false} />
        <Line name="S&P 500 (SPY)" dataKey="spy" stroke="#dde7ef" strokeWidth={1.5} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  </div>
)
