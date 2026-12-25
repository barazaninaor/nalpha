import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { isLoggedIn, logOut } from '../api'

const YEAR = new Date().getFullYear()
const LINKS = ['Dashboard', 'Screener', 'Calculator', 'Scanner', 'Portfolio', 'Agents', 'Backtest', 'Bots', 'Strategy']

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
          {loggedIn && LINKS.map((name) => <NavLink key={name} to={`/${name.toLowerCase()}`}>{name}</NavLink>)}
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
