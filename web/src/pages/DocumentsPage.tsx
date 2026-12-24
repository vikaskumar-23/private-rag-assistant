import { CheckCircle2, FileText, LoaderCircle, Trash2, TriangleAlert, Upload } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { api, isShowcase, type DocumentInfo } from '../api'
import { DEMO_ONLY } from '../api/showcase'
import { StatePanel } from '../components/StatePanel'
import { useDocuments } from '../hooks/useDocuments'
import { dayLabel } from '../lib/format'

export function DocumentsPage() {
  const { documents, loading, error, refresh } = useDocuments()
  const [dragging, setDragging] = useState(false)
  const [message, setMessage] = useState<{ kind: 'error' | 'info'; text: string } | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  async function upload(files: File[]) {
    const pdfs = files.filter((f) => f.name.toLowerCase().endsWith('.pdf'))
    if (pdfs.length !== files.length) {
      setMessage({ kind: 'error', text: 'Only PDF files can be added. Other files were skipped.' })
    }
    if (!pdfs.length) return
    try {
      await api.uploadDocuments(pdfs)
      setMessage({
        kind: 'info',
        text: `Indexing ${pdfs.length === 1 ? pdfs[0]!.name : `${pdfs.length} PDFs`}…`,
      })
      refresh()
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message })
    }
  }

  async function remove(doc: DocumentInfo) {
    if (!window.confirm(`Delete ${doc.filename}? Chats will no longer be able to cite it.`)) return
    try {
      await api.deleteDocument(doc.id)
      setMessage({ kind: 'info', text: `Deleted ${doc.filename}.` })
      refresh()
    } catch (e) {
      setMessage({ kind: 'error', text: (e as Error).message })
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    if (!isShowcase) void upload(Array.from(event.dataTransfer.files))
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 py-8 md:px-8">
        <h1 className="text-xl font-semibold">Documents</h1>
        <p className="mt-1 text-ink-soft">
          PDFs are split into passages and indexed on this computer. Choose which ones a chat may
          use from the chat page.
        </p>

        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`mt-6 flex flex-col items-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center ${
            dragging ? 'border-ink bg-mark/30' : 'border-rule bg-paper'
          }`}
        >
          <Upload aria-hidden className="size-7 text-ink-soft" />
          <p className="font-semibold">Drop PDFs here</p>
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            className="sr-only"
            aria-label="Choose PDF files"
            onChange={(e) => {
              void upload(Array.from(e.target.files ?? []))
              e.target.value = ''
            }}
          />
          <button
            type="button"
            disabled={isShowcase}
            onClick={() => inputRef.current?.click()}
            className="rounded-lg bg-ink px-4 py-2 font-semibold text-paper hover:bg-ink/90 disabled:bg-rule disabled:text-ink-soft"
          >
            Choose PDFs
          </button>
          <p className="text-sm text-ink-soft">{isShowcase ? DEMO_ONLY : 'Up to 50 MB each'}</p>
        </div>

        <p
          aria-live="polite"
          className={`mt-4 min-h-6 ${message?.kind === 'error' ? 'text-danger' : 'text-ink-soft'}`}
        >
          {message?.text}
        </p>

        {loading && <StatePanel kind="loading" title="Loading documents…" />}
        {error && (
          <StatePanel kind="error" title="Documents could not be loaded">
            {error}
          </StatePanel>
        )}
        {!loading && !error && documents.length === 0 && (
          <StatePanel kind="empty" title="No documents yet">
            Add a PDF above to start asking questions about it.
          </StatePanel>
        )}
        {documents.length > 0 && (
          <div
            className="relative mt-2 overflow-x-auto rounded-lg border border-rule bg-paper"
            tabIndex={0}
            role="region"
            aria-label="Documents table"
          >
            <table className="w-full text-left">
              <caption className="sr-only">Uploaded documents</caption>
              <thead className="border-b border-rule bg-mist/60 text-sm text-ink-soft">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-semibold">
                    Name
                  </th>
                  <th scope="col" className="px-4 py-2.5 text-right font-semibold">
                    Pages
                  </th>
                  <th scope="col" className="px-4 py-2.5 text-right font-semibold">
                    Chunks
                  </th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">
                    Status
                  </th>
                  <th scope="col" className="px-4 py-2.5 font-semibold">
                    Added
                  </th>
                  <th scope="col" className="px-4 py-2.5">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {documents.map((d) => (
                  <tr key={d.id} className="border-b border-rule last:border-0">
                    <td className="px-4 py-3">
                      <span className="flex items-center gap-2">
                        <FileText aria-hidden className="size-4.5 shrink-0 text-ink-soft" />
                        <span className="min-w-44 break-words">{d.filename}</span>
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">{d.pages ?? '–'}</td>
                    <td className="px-4 py-3 text-right">
                      {d.status === 'processing' ? '–' : d.chunks}
                    </td>
                    <td className="px-4 py-3">
                      <Status doc={d} />
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{dayLabel(d.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      {!isShowcase && (
                        <button
                          type="button"
                          onClick={() => remove(d)}
                          className="rounded p-1.5 text-ink-soft hover:bg-mist hover:text-danger"
                        >
                          <Trash2 aria-hidden className="size-4.5" />
                          <span className="sr-only">Delete {d.filename}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function Status({ doc }: { doc: DocumentInfo }) {
  if (doc.status === 'processing')
    return (
      <span className="flex items-center gap-1.5">
        <LoaderCircle aria-hidden className="size-4.5 animate-spin" /> Indexing
      </span>
    )
  if (doc.status === 'failed')
    return (
      <span className="flex items-center gap-1.5 text-danger">
        <TriangleAlert aria-hidden className="size-4.5" /> Failed
      </span>
    )
  return (
    <span className="flex items-center gap-1.5">
      <CheckCircle2 aria-hidden className="size-4.5" />
      {doc.chunks === 0 ? 'Ready, no text found (scanned PDF?)' : 'Ready'}
    </span>
  )
}
