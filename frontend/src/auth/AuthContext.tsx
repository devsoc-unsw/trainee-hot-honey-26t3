import { googleLogout } from '@react-oauth/google'
import { useEffect, useState, type ReactNode } from 'react'

import { AuthContext, type User } from './context'

/**
 * Holds the logged-in user for the whole app.
 *
 * The session itself lives in an httpOnly cookie set by the backend; JS never
 * sees the token. On page load we ask the backend "who am I?" — if the cookie
 * is still valid (7 days), the user is logged in without clicking anything.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetch('/api/auth/me')
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null) // backend down -> treat as logged out
      .then((me: User | null) => {
        if (cancelled) return
        setUser(me)
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  async function loginWithGoogle(credential: string) {
    setError(null)
    try {
      const res = await fetch('/api/auth/google', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential }),
      })
      if (!res.ok) throw new Error(`status ${res.status}`)
      setUser(await res.json())
    } catch {
      setError('Login failed. Please try again.')
    }
  }

  async function logout() {
    await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {})
    googleLogout()
    setUser(null)
  }

  return (
    <AuthContext.Provider value={{ user, loading, error, loginWithGoogle, logout }}>
      {children}
    </AuthContext.Provider>
  )
}
