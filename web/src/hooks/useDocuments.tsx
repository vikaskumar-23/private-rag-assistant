import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type DocumentInfo, type ProcessProgress } from '../api'

interface DocumentsValue {
  documents: DocumentInfo[]
  loading: boolean
  error: string | null
  progress: ProcessProgress | null
  refresh: () => void
  process: () => Promise<void>
}

const DocumentsContext = createContext<DocumentsValue | null>(null)

/** Shared document list. While documents are being processed it re-reads the list and the
 * progress every second, so the panel and the chat both see when everything is ready. */
export function DocumentsProvider({ children }: { children: ReactNode }) {
  const [documents, setDocuments] = useState<DocumentInfo[]>([])
  const [progress, setProgress] = useState<ProcessProgress | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let cancelled = false
    Promise.all([api.listDocuments(), api.processProgress()])
      .then(
        ([list, p]) => {
          if (cancelled) return
          setDocuments(list)
          setProgress(p)
          setError(null)
        },
        (e: Error) => !cancelled && setError(e.message),
      )
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [version])

  const refresh = useCallback(() => setVersion((v) => v + 1), [])

  const busy = Boolean(progress?.running) || documents.some((d) => d.status === 'processing')
  useEffect(() => {
    if (!busy) return
    const timer = window.setInterval(refresh, 1000)
    return () => window.clearInterval(timer)
  }, [busy, refresh])

  const process = useCallback(async () => {
    setProgress(await api.processDocuments())
    refresh()
  }, [refresh])

  return (
    <DocumentsContext.Provider value={{ documents, loading, error, progress, refresh, process }}>
      {children}
    </DocumentsContext.Provider>
  )
}

export function useDocuments(): DocumentsValue {
  const value = useContext(DocumentsContext)
  if (!value) throw new Error('useDocuments must be used inside DocumentsProvider')
  return value
}
