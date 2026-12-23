import { Link } from 'react-router-dom'
import { isLoggedIn } from '../api'
import { Card } from '../components/ui'

export const Home = () => (
  <div className="home">
    <h1 className="hero-title">Nalpha</h1>
    <p className="hero-text">
      Sells options when they are expensive, buys them when they are cheap, and knows the most it can lose before every trade.
    </p>
    <div className="actions">
      <Link className="button" to={isLoggedIn() ? '/dashboard' : '/login'}>{isLoggedIn() ? 'Open dashboard' : 'Log in'}</Link>
    </div>
    <div className="grid three">
      <Card title="Volatility first">
        <p>Implied volatility rank decides the strategy: credit trades when it is high, debit trades when it is low.</p>
      </Card>
      <Card title="A view on direction">
        <p>Trend, levels, breakouts, gaps and volume become one score that tilts each trade bullish, bearish or neutral.</p>
      </Card>
      <Card title="Risk has a veto">
        <p>Every trade has a defined maximum loss. The Risk Manager can refuse any of them, and nothing can overrule it.</p>
      </Card>
    </div>
  </div>
)
