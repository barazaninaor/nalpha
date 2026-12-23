import { useCallback, useEffect, useState } from 'react'

const BASE = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')
const TOKEN = 'nalpha_token'

export const isLoggedIn = () => Boolean(localStorage.getItem(TOKEN))
export const logOut = () => {
  localStorage.removeItem(TOKEN)
  window.location.hash = '#/login'
}

export async function request<T>(path: string, body?: unknown): Promise<T> {
  const token = localStorage.getItem(TOKEN)
  let response: Response
  try {
    response = await fetch(BASE + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: {
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('The server is not reachable. Try again in a minute.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && token) logOut()
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status})`)
  }
  return data as T
}

export async function logIn(username: string, password: string) {
  const { token } = await request<{ token: string }>('/auth/login', { username, password })
  localStorage.setItem(TOKEN, token)
}

/** Loads a path and reports whether it is slow, because the free server sleeps when idle. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null })
  const [slow, setSlow] = useState(false)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (!path) return
    let active = true
    const timer = setTimeout(() => active && setSlow(true), 4000)
    request<T>(path)
      .then((data) => active && setState({ path, data }))
      .catch((error: Error) => active && setState({ path, error: error.message }))
      .finally(() => {
        clearTimeout(timer)
        if (active) setSlow(false)
      })
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [path, version])
  const reload = useCallback(() => setVersion((v) => v + 1), [])
  const current = state.path === path ? state : { data: undefined, error: undefined }
  return { data: current.data, error: current.error, slow, reload }
}
