import React, { createContext, useContext, useEffect, useState } from 'react'
import { api, User } from '../api/client'
import { applyTheme, getSavedTheme, ThemeId } from '../theme/themes'

interface AuthContextValue {
  user: User | null
  needsSetup: boolean
  loading: boolean
  theme: ThemeId
  setTheme: (id: ThemeId) => void
  refresh: () => Promise<void>
  setUser: (u: User | null) => void
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [needsSetup, setNeedsSetup] = useState(false)
  const [loading, setLoading] = useState(true)
  const [theme, setThemeState] = useState<ThemeId>(getSavedTheme())

  const setTheme = (id: ThemeId) => {
    setThemeState(id)
    applyTheme(id)
    if (user) {
      api.updateProfile({ preferred_theme: id }).catch(() => {})
    }
  }

  const refresh = async () => {
    setLoading(true)
    try {
      const st = await api.authStatus()
      setNeedsSetup(st.needs_setup)
      if (!st.needs_setup) {
        try {
          const me = await api.me()
          setUser(me)
          if (me.preferred_theme) {
            setThemeState(me.preferred_theme)
            applyTheme(me.preferred_theme)
          }
        } catch {
          setUser(null)
        }
      } else {
        setUser(null)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    applyTheme(theme)
    refresh()
  }, [])

  const logout = async () => {
    try {
      await api.logout()
    } finally {
      setUser(null)
    }
  }

  return (
    <AuthContext.Provider value={{ user, needsSetup, loading, theme, setTheme, refresh, setUser, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
