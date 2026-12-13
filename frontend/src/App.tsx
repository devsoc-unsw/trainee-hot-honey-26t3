import { GoogleLogin } from '@react-oauth/google'

import { useAuth } from './auth/useAuth'

function App() {
  const { user, loading, error, loginWithGoogle, logout } = useAuth()

  if (loading) return <p>Loading…</p>

  if (!user) {
    return (
      <main>
        <h1>Hot Honey</h1>
        <GoogleLogin
          onSuccess={(res) => res.credential && loginWithGoogle(res.credential)}
          onError={() => alert('Google sign-in failed')}
        />
        {error && <p role="alert">{error}</p>}
      </main>
    )
  }

  return (
    <main>
      <p>Hi, {user.name ?? user.email}</p>
      <button type="button" onClick={logout}>
        Log out
      </button>
    </main>
  )
}

export default App
