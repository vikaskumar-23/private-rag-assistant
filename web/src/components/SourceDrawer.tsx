import { LoaderCircle, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type Citation, type PageText } from '../api'
import { findPassage } from '../lib/highlight'

interface Props {
  citation: Citation
  onClose: () => void
}

/** The cited page, shown like a sheet of paper with the passage highlighted.
 * Rendered with a key per citation, so each citation starts from a clean state. */
export function SourceDrawer({ citation, onClose }: Props) {
  const [page, setPage] = useState<PageText | null>(null)
  const [error, setError] = useState<string | null>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const markRef = useRef<HTMLElement>(null)
  const returnFocus = useRef<Element | null>(null)

  useEffect(() => {
    returnFocus.current = document.activeElement
    return () => (returnFocus.current as HTMLElement | null)?.focus?.()
  }, [])

  useEffect(() => {
    let cancelled = false
    headingRef.current?.focus()
    api.getPage(citation.document_id, citation.page).then(
      (p) => !cancelled && setPage(p),
      (e: Error) => !cancelled && setError(e.message),
    )
    return () => {
      cancelled = true
    }
  }, [citation])

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: 'center' })
  }, [page])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const match = page ? findPassage(page.text, citation.text) : null

  return (
    <aside
      aria-labelledby="source-heading"
      className="fixed inset-0 z-40 flex flex-col bg-canvas lg:static lg:z-auto lg:w-[30rem] lg:shrink-0 lg:border-l lg:border-rule"
    >
      <div className="flex items-start justify-between gap-3 border-b border-rule bg-paper px-5 py-4">
        <div className="min-w-0">
          <h2 id="source-heading" ref={headingRef} tabIndex={-1} className="truncate font-semibold">
            {citation.filename}
          </h2>
          <p className="text-sm text-ink-soft">
            Source [{citation.n}], page {citation.page}
            {page ? ` of ${page.pages}` : ''}
          </p>
        </div>
        <button type="button" onClick={onClose} className="rounded p-1.5 hover:bg-mist">
          <X aria-hidden className="size-5" />
          <span className="sr-only">Close source</span>
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <article className="mx-auto max-w-prose rounded-sm bg-paper px-6 py-7 shadow-[0_1px_2px_rgba(24,33,47,0.12),0_0_0_1px_rgba(24,33,47,0.06)]">
          {!page && !error && (
            <p role="status" className="flex items-center gap-2 text-ink-soft">
              <LoaderCircle aria-hidden className="size-4 animate-spin" />
              Opening page {citation.page}…
            </p>
          )}
          {error && (
            <div role="alert" className="space-y-3">
              <p className="text-danger">The page could not be opened: {error}</p>
              <p className="text-sm text-ink-soft">The cited passage:</p>
              <p className="highlight">{citation.text}</p>
            </div>
          )}
          {page && (
            <div className="whitespace-pre-wrap text-[0.95rem] leading-7">
              {match ? (
                <>
                  {page.text.slice(0, match.start)}
                  <mark ref={markRef} className="highlight text-ink">
                    {page.text.slice(match.start, match.end)}
                  </mark>
                  {page.text.slice(match.end)}
                </>
              ) : (
                <>
                  <p className="mb-4 text-sm text-ink-soft">
                    The passage could not be located exactly on this page. Cited text:
                  </p>
                  <p className="highlight mb-6">{citation.text}</p>
                  {page.text}
                </>
              )}
            </div>
          )}
        </article>
      </div>
    </aside>
  )
}
