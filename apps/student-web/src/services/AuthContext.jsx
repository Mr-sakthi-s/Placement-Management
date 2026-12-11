import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import * as api from './api.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!api.getToken()) { setLoading(false); return }
    api.currentUser().then(setUser).catch(() => { api.clearToken(); setUser(null) }).finally(() => setLoading(false))
  }, [])

  const value = useMemo(() => ({
    user, loading,
    async signIn(email, password) { const loggedIn = await api.login(email, password); setUser(loggedIn); return loggedIn },
    async signOut() { try { await api.logout() } finally { api.clearToken(); setUser(null) } },
    async updatePassword(current, next) { const updated = await api.changePassword(current, next); setUser(updated); return updated },
  }), [user, loading])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
