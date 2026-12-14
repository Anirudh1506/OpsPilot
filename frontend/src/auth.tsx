import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, setUnauthorizedHandler, tokenStore, type AuthResponse, type User } from './api.ts'

type Auth = { user: User | null; loading: boolean; signIn: (r: AuthResponse) => void; signOut: () => void }

export const AuthContext = createContext<Auth | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(() => tokenStore.get() !== null)

  const signOut = () => {
    tokenStore.clear()
    setUser(null)
  }

  useEffect(() => {
    setUnauthorizedHandler(signOut) // expired or revoked token anywhere -> back to login
    if (tokenStore.get()) {
      api.me().then(setUser).catch(signOut).finally(() => setLoading(false))
    }
  }, [])

  const signIn = (r: AuthResponse) => {
    tokenStore.set(r.token)
    setUser(r.user)
  }

  return <AuthContext.Provider value={{ user, loading, signIn, signOut }}>{children}</AuthContext.Provider>
}

export function useAuth(): Auth {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}
