import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { isLoggedIn, logOut } from '../api'

const YEAR = new Date().getFullYear()
/** The owner's own tools, and apart from them everything of the bots and agents. */
const GROUPS: [title: string, links: [name: string, path: string][]][] = [
  ['User Tools', [['Dashboard', '/dashboard'], ['Portfolio', '/portfolio'], ['Transactions', '/transactions'], ['Screener', '/screener'], ['Calculator', '/calculator']]],
  ['Bots & Agents', [['Dashboard', '/bots/dashboard'], ['Portfolio', '/bots/portfolio'], ['Transactions', '/bots/transactions'], ['Scanner', '/scanner'], ['Agents', '/agents'], ['Bots', '/bots'], ['Backtest', '/backtest'], ['Strategy', '/strategy']]],
]

export const Layout = () => {
  const [open, setOpen] = useState(false)
  useLocation() // re-render on navigation, so the login state is current
  const loggedIn = isLoggedIn()
  return (
    <div className="shell">
      <nav className="navbar">
        <Link to="/" className="brand" onClick={() => setOpen(false)}>
          <img src={`${import.meta.env.BASE_URL}favicon.svg`} alt="" />
          Nalpha
        </Link>
        <button className="menu-toggle" aria-expanded={open} aria-label="Menu" onClick={() => setOpen(!open)}>
          <span /><span /><span />
        </button>
        <div className={`menu ${open ? 'open' : ''}`} onClick={() => setOpen(false)}>
          {loggedIn && <div className="groups">{GROUPS.map(([title, links]) => (
            <div key={title} className="group" role="group" aria-label={title}>
              <span className="group-title">{title}</span>
              <div>{links.map(([name, path]) => <NavLink key={path} to={path} end={path === '/bots'}>{name}</NavLink>)}</div>
            </div>
          ))}</div>}
          {loggedIn
            ? <button className="pill" onClick={logOut}>Log Out</button>
            : <Link className="pill" to="/login">Log In</Link>}
        </div>
      </nav>
      <main><Outlet /></main>
      <footer>
        <span><b>Nalpha</b> © {YEAR}</span>
        <span>Virtual money. A research tool, not investment advice.</span>
        <span>Created by <b>Naor Barazani</b></span>
      </footer>
    </div>
  )
}
