import { useCallback, useEffect, useState } from 'react'
import { api, type DocumentInfo } from '../api'

/** The document list, refreshed every 1.5 s while any document is still being indexed. */
export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let cancelled = false
    api
      .listDocuments()
      .then(
        (list) => {
          if (cancelled) return
          setDocuments(list)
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

  const indexing = documents.some((d) => d.status === 'processing')
  useEffect(() => {
    if (!indexing) return
    const timer = window.setInterval(refresh, 1500)
    return () => window.clearInterval(timer)
  }, [indexing, refresh])

  return { documents, loading, error, refresh }
}
