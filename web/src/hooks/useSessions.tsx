import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type Session } from '../api'

interface SessionsValue {
  sessions: Session[]
  error: string | null
  refresh: () => void
  remove: (id: string) => Promise<void>
}

const SessionsContext = createContext<SessionsValue | null>(null)

export function SessionsProvider({ children }: { children: ReactNode }) {
  const [sessions, setSessions] = useState<Session[]>([])
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let cancelled = false
    api.listSessions().then(
      (list) => {
        if (cancelled) return
        setSessions(list)
        setError(null)
      },
      (e: Error) => !cancelled && setError(e.message),
    )
    return () => {
      cancelled = true
    }
  }, [version])

  const refresh = useCallback(() => setVersion((v) => v + 1), [])

  const remove = useCallback(
    async (id: string) => {
      await api.deleteSession(id)
      refresh()
    },
    [refresh],
  )

  return (
    <SessionsContext.Provider value={{ sessions, error, refresh, remove }}>
      {children}
    </SessionsContext.Provider>
  )
}

export function useSessions(): SessionsValue {
  const value = useContext(SessionsContext)
  if (!value) throw new Error('useSessions must be used inside SessionsProvider')
  return value
}
