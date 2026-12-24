import { FileText, LoaderCircle, Plus, X } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import type { DocumentInfo } from '../api'

interface Props {
  documents: DocumentInfo[]
  selected: string[]
  onChange: (ids: string[]) => void
  disabled?: boolean
}

/** Which documents this chat may answer from. Nothing selected means a normal chat. */
export function ScopePicker({ documents, selected, onChange, disabled }: Props) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const wrapperRef = useRef<HTMLDivElement>(null)
  const byId = new Map(documents.map((d) => [d.id, d]))
  const chosen = selected.map((id) => byId.get(id)).filter((d): d is DocumentInfo => Boolean(d))
  const available = documents.filter((d) => d.status !== 'failed')

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (
        e instanceof KeyboardEvent
          ? e.key === 'Escape'
          : !wrapperRef.current?.contains(e.target as Node)
      )
        setOpen(false)
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])

  const toggle = (id: string) =>
    onChange(selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id])

  return (
    <div
      ref={wrapperRef}
      className="relative flex min-w-0 flex-1 basis-full flex-wrap items-center gap-2 text-sm sm:basis-auto"
    >
      <span className="text-ink-soft">Documents</span>
      {chosen.length === 0 && <span className="text-ink-soft">none, so this is a normal chat</span>}
      {chosen.map((d) => (
        <span
          key={d.id}
          className="inline-flex items-center gap-1.5 rounded-md bg-mist py-1 pl-2 pr-1"
        >
          {d.status === 'processing' ? (
            <LoaderCircle aria-hidden className="size-3.5 animate-spin" />
          ) : (
            <FileText aria-hidden className="size-3.5" />
          )}
          <span className="max-w-48 truncate">{d.filename}</span>
          {d.status === 'processing' && <span className="text-ink-soft">indexing</span>}
          {!disabled && (
            <button
              type="button"
              onClick={() => toggle(d.id)}
              className="grid size-6 place-items-center rounded hover:bg-rule"
            >
              <X aria-hidden className="size-4.5" />
              <span className="sr-only">Remove {d.filename} from this chat</span>
            </button>
          )}
        </span>
      ))}
      {!disabled && (
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-controls={panelId}
          className="inline-flex items-center gap-1 rounded-md border border-dashed border-rule px-2 py-1 hover:border-ink"
        >
          <Plus aria-hidden className="size-3.5" />
          Add
        </button>
      )}
      {open && (
        <div
          id={panelId}
          className="absolute left-0 top-full z-20 mt-2 w-80 rounded-lg border border-rule bg-paper p-3 shadow-[0_8px_24px_rgba(24,33,47,0.14)]"
        >
          {available.length === 0 ? (
            <p className="text-ink-soft">
              No documents yet.{' '}
              <Link to="/documents" className="font-semibold text-ink underline">
                Upload PDFs
              </Link>{' '}
              or attach one in the chat bar.
            </p>
          ) : (
            <fieldset>
              <legend className="mb-2 font-semibold">Answer from these documents</legend>
              <ul className="max-h-64 space-y-1 overflow-y-auto">
                {available.map((d) => (
                  <li key={d.id}>
                    <label className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 hover:bg-mist">
                      <input
                        type="checkbox"
                        checked={selected.includes(d.id)}
                        onChange={() => toggle(d.id)}
                        className="size-4 accent-ink"
                      />
                      <span className="truncate">{d.filename}</span>
                      {d.pages !== null && (
                        <span className="ml-auto shrink-0 text-ink-soft">{d.pages} pages</span>
                      )}
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          )}
        </div>
      )}
    </div>
  )
}
