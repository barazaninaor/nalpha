import { Link } from 'react-router-dom'
import { isLoggedIn } from '../api'
import { Card } from '../components/ui'

export const Home = () => (
  <div className="home">
    <h1 className="hero-title">Nalpha</h1>
    <p className="hero-text">
      Your desk for trading options: find a trade, measure its risk, send it, and keep a record of every decision.
    </p>
    <div className="actions">
      <Link className="button" to={isLoggedIn() ? '/dashboard' : '/login'}>{isLoggedIn() ? 'Open Dashboard' : 'Log In'}</Link>
    </div>
    <div className="grid three">
      <Card title="Decide">
        <p>The Screener finds symbols where options are expensive. The Calculator shows the chart, the chances, the Greeks and how many contracts fit your portfolio.</p>
      </Card>
      <Card title="Know your risk">
        <p>Your IBKR portfolio in one place: returns, the most you can lose, what a market fall would do, and which trades need attention today.</p>
      </Card>
      <Card title="Keep a record">
        <p>Every trade is written down once, from IBKR, from this site or from a picture. The bots test ideas beside you with virtual money, and have their own pages.</p>
      </Card>
    </div>
  </div>
)
