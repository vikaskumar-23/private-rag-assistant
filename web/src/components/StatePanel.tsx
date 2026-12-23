import { AlertCircle, LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'

interface Props {
  kind: 'empty' | 'loading' | 'error'
  title: string
  children?: ReactNode
}

/** The one place empty, loading and error states are drawn, so they look the same everywhere. */
export function StatePanel({ kind, title, children }: Props) {
  return (
    <div
      role={kind === 'error' ? 'alert' : 'status'}
      className="mx-auto flex max-w-md flex-col items-center gap-3 px-6 py-16 text-center"
    >
      {kind === 'loading' && (
        <LoaderCircle aria-hidden className="size-6 animate-spin text-ink-soft" />
      )}
      {kind === 'error' && <AlertCircle aria-hidden className="size-6 text-danger" />}
      <p className="text-lg font-semibold">{title}</p>
      {children && <div className="text-ink-soft">{children}</div>}
    </div>
  )
}
