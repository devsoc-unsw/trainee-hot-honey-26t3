import { createContext } from 'react'

export type User = {
  id: number
  email: string
  name: string | null
  picture: string | null
}

export type AuthState = {
  user: User | null
  loading: boolean // true while checking the session cookie on page load
  error: string | null
  loginWithGoogle: (credential: string) => Promise<void>
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthState | null>(null)
