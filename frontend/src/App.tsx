import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Agents } from './pages/Agents'
import { Backtest } from './pages/Backtest'
import { Bots } from './pages/Bots'
import { Calculator } from './pages/Calculator'
import { Dashboard } from './pages/Dashboard'
import { Home } from './pages/Home'
import { Login } from './pages/Login'
import { Portfolio } from './pages/Portfolio'
import { Scanner } from './pages/Scanner'
import { Screener } from './pages/Screener'
import { Strategy } from './pages/Strategy'
import { RequireLogin } from './components/RequireLogin'

// Hash routing: GitHub Pages serves one file and knows nothing about routes.
export const App = () => (
  <HashRouter>
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="login" element={<Login />} />
        <Route element={<RequireLogin />}>
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="screener" element={<Screener />} />
          <Route path="calculator" element={<Calculator />} />
          <Route path="scanner" element={<Scanner />} />
          <Route path="portfolio" element={<Portfolio />} />
          <Route path="agents" element={<Agents />} />
          <Route path="backtest" element={<Backtest />} />
          <Route path="bots" element={<Bots />} />
          <Route path="strategy" element={<Strategy />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  </HashRouter>
)
