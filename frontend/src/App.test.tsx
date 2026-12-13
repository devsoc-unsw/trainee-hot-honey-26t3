import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import App from './App'
import { AuthProvider } from './auth/AuthContext'

// ---- Fake Google: the button immediately "succeeds" with a fake ID token ----
const googleLogout = vi.fn()
vi.mock('@react-oauth/google', () => ({
  GoogleLogin: ({ onSuccess }: { onSuccess: (r: { credential?: string }) => void }) => (
    <button onClick={() => onSuccess({ credential: 'fake-google-id-token' })}>
      Sign in with Google
    </button>
  ),
  googleLogout: () => googleLogout(),
}))

// ---- Fake backend ----
const USER = { id: 1, email: 'tester@example.com', name: 'Tester', picture: null }

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

type Route = (init?: RequestInit) => Response | Promise<Response>
function mockBackend(routes: Record<string, Route>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`
    const handler = routes[key]
    if (!handler) throw new Error(`Unexpected request: ${key}`)
    return handler(init)
  })
}

function renderApp() {
  return render(
    <AuthProvider>
      <App />
    </AuthProvider>,
  )
}

beforeEach(() => googleLogout.mockReset())

describe('page load', () => {
  it('shows the Google button when there is no session', async () => {
    mockBackend({ 'GET /api/auth/me': () => json(401, { detail: 'Not logged in' }) })
    renderApp()
    expect(await screen.findByRole('button', { name: /sign in with google/i })).toBeInTheDocument()
  })

  it('skips login when the session cookie is still valid', async () => {
    mockBackend({ 'GET /api/auth/me': () => json(200, USER) })
    renderApp()
    expect(await screen.findByText(/hi, tester/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /sign in with google/i })).not.toBeInTheDocument()
  })

  it('shows a loading state while checking the session', () => {
    mockBackend({ 'GET /api/auth/me': () => new Promise(() => {}) }) // never resolves
    renderApp()
    expect(screen.getByText(/loading/i)).toBeInTheDocument()
  })

  it('falls back to the login screen if the backend is unreachable', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    renderApp()
    expect(await screen.findByRole('button', { name: /sign in with google/i })).toBeInTheDocument()
  })
})

describe('logging in', () => {
  it('sends the Google ID token to the backend and shows the user', async () => {
    const fetchMock = mockBackend({
      'GET /api/auth/me': () => json(401, {}),
      'POST /api/auth/google': () => json(200, USER),
    })
    renderApp()

    await userEvent.click(await screen.findByRole('button', { name: /sign in with google/i }))

    expect(await screen.findByText(/hi, tester/i)).toBeInTheDocument()
    const [, init] = fetchMock.mock.calls.find(([url]) => url === '/api/auth/google')!
    expect(JSON.parse(String(init!.body))).toEqual({ credential: 'fake-google-id-token' })
    expect(new Headers(init!.headers).get('Content-Type')).toBe('application/json')
  })

  it('shows an error and stays logged out if the backend rejects the token', async () => {
    mockBackend({
      'GET /api/auth/me': () => json(401, {}),
      'POST /api/auth/google': () => json(401, { detail: 'Invalid Google token' }),
    })
    renderApp()

    await userEvent.click(await screen.findByRole('button', { name: /sign in with google/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/login failed/i)
    expect(screen.getByRole('button', { name: /sign in with google/i })).toBeInTheDocument()
  })

  it('falls back to the email when the user has no name', async () => {
    mockBackend({ 'GET /api/auth/me': () => json(200, { ...USER, name: null }) })
    renderApp()
    expect(await screen.findByText(/hi, tester@example.com/i)).toBeInTheDocument()
  })
})

describe('logging out', () => {
  it('clears the session on the backend and returns to the login screen', async () => {
    const fetchMock = mockBackend({
      'GET /api/auth/me': () => json(200, USER),
      'POST /api/auth/logout': () => json(200, { ok: true }),
    })
    renderApp()

    await userEvent.click(await screen.findByRole('button', { name: /log out/i }))

    expect(await screen.findByRole('button', { name: /sign in with google/i })).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/auth/logout', expect.objectContaining({ method: 'POST' }))
    expect(googleLogout).toHaveBeenCalled()
  })
})
