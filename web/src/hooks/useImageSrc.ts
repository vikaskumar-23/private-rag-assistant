import { useEffect, useState } from 'react'
import { api } from '../api'

/** An <img> src for an API file: fetched with the sign-in headers on the hosted copy. */
export function useImageSrc(url: string | null): string | null {
  const [src, setSrc] = useState<string | null>(null)
  useEffect(() => {
    if (!url) return
    let cancelled = false
    let created: string | null = null
    api.imageSrc(url).then(
      (s) => {
        if (s.startsWith('blob:')) created = s
        if (!cancelled) setSrc(s)
      },
      () => !cancelled && setSrc(null),
    )
    return () => {
      cancelled = true
      if (created) URL.revokeObjectURL(created)
    }
  }, [url])
  return url ? src : null
}
