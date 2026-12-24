import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { logIn } from '../api'
import { Title } from '../components/ui'

export const Login = () => {
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await logIn(String(form.get('username')), String(form.get('password')))
      navigate('/dashboard')
    } catch (reason) {
      setError((reason as Error).message)
      setBusy(false)
    }
  }
  return (
    <>
      <Title>Log In</Title>
      <form className="login card" onSubmit={submit}>
        <label>Email<input name="username" type="email" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p className="down" role="alert">{error}</p>}
        <button className="button" disabled={busy}>{busy ? 'Logging in' : 'Log In'}</button>
        {busy && <p className="muted">The first login after a quiet period can take up to a minute.</p>}
      </form>
    </>
  )
}
