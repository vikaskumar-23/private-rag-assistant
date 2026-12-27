import { Check, FileText, Image as ImageIcon, LoaderCircle, Trash2, Upload } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { isHosted, type DocumentInfo, type ProcessProgress } from '../api'

interface Props {
  documents: DocumentInfo[]
  progress: ProcessProgress | null
  onProcess: () => Promise<void>
  onUpload: (files: File[]) => Promise<void>
  onRemove: (doc: DocumentInfo) => Promise<void>
  /** Only the samples: in the recorded demo and signed out, files cannot be added or removed. */
  samplesOnly?: boolean
}

const ACCEPT = '.pdf,application/pdf,image/png,image/jpeg,image/webp'

function statusText(d: DocumentInfo): string {
  if (d.status === 'added') return 'Not processed yet'
  if (d.status === 'processing') return 'Processing…'
  if (d.status === 'failed') return 'Could not be read · process again to retry'
  return d.kind === 'image' ? 'Ready · described and searchable' : `Ready · ${d.chunks} passages`
}

const STEPS = [
  { key: 'read', label: 'Read pages and describe images' },
  { key: 'split', label: 'Split into passages' },
  { key: 'embed', label: 'Turn passages into vectors' },
  { key: 'ready', label: 'Ready to chat' },
] as const

/** "Your documents": add PDFs and images, then index them with one button. */
export function DocumentsPanel({
  documents,
  progress,
  onProcess,
  onUpload,
  onRemove,
  samplesOnly,
}: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState<string | null>(null)
  const running = Boolean(progress?.running)
  // "processing" with no run going means the server stopped mid-run: processing again picks it up.
  const todo = documents.some(
    (d) => d.status === 'added' || d.status === 'failed' || (d.status === 'processing' && !running),
  )

  async function run(action: () => Promise<void>) {
    setError(null)
    try {
      await action()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function drop(e: DragEvent) {
    e.preventDefault()
    void run(() => onUpload([...e.dataTransfer.files]))
  }

  const current = progress?.step === 'describe' ? 'read' : progress?.step
  const reached = (key: string) =>
    progress?.step === 'ready' ||
    STEPS.findIndex((s) => s.key === key) < STEPS.findIndex((s) => s.key === current)
  const counts: Record<string, string> = {
    read: progress?.pages ? `${progress.pages} pages` : '',
    split: progress?.chunks ? `${progress.chunks} passages` : '',
    embed: progress?.chunks ? `${progress.chunks} vectors` : '',
    ready: '',
  }

  return (
    <section aria-labelledby="docs-heading" className="flex flex-col gap-4 p-4">
      <h2 id="docs-heading" className="font-semibold">
        {samplesOnly ? 'Sample documents' : 'Your documents'}
      </h2>

      {samplesOnly ? (
        isHosted && <p className="text-sm text-ink-soft">Sign in to add your own files.</p>
      ) : (
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={drop}
          className="rounded-lg border border-dashed border-rule p-3 text-center text-sm text-ink-soft"
        >
          <button
            type="button"
            onClick={() => input.current?.click()}
            className="inline-flex items-center gap-2 rounded-md px-2 py-1 font-semibold text-ink hover:bg-mist"
          >
            <Upload aria-hidden className="size-4.5" />
            Add PDFs or images
          </button>
          <p className="mt-1">
            <span className="hidden md:inline">Or drop files here. </span>
            {isHosted ? 'Only your account can see them.' : 'They stay on this computer.'}
          </p>
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPT}
            tabIndex={-1}
            className="hidden"
            onChange={(e) => {
              const files = [...(e.target.files ?? [])]
              e.target.value = ''
              if (files.length) void run(() => onUpload(files))
            }}
          />
        </div>
      )}

      {documents.length > 0 && (
        <ul className="flex flex-col gap-1">
          {documents.map((d) => (
            <li
              key={d.id}
              className="group grid grid-cols-[18px_1fr_auto] items-start gap-2.5 rounded-md p-2 hover:bg-mist"
            >
              {d.kind === 'image' ? (
                <ImageIcon aria-hidden className="mt-0.5 size-4.5 text-ink-soft" />
              ) : (
                <FileText aria-hidden className="mt-0.5 size-4.5 text-ink-soft" />
              )}
              <span className="min-w-0">
                <span className="block break-words text-sm">{d.filename}</span>
                <span
                  className={`text-sm ${d.status === 'failed' ? 'text-danger' : 'text-ink-soft'}`}
                >
                  {statusText(d)}
                </span>
              </span>
              {!samplesOnly && (
                <button
                  type="button"
                  disabled={d.status === 'processing'}
                  onClick={() => {
                    if (window.confirm(`Remove ${d.filename}? Its passages are deleted too.`))
                      void run(() => onRemove(d))
                  }}
                  className="rounded p-1.5 text-ink-soft hover:bg-paper hover:text-danger disabled:opacity-40"
                >
                  <Trash2 aria-hidden className="size-4.5" />
                  <span className="sr-only">Remove {d.filename}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <div>
        {(todo || running) && (
          <button
            type="button"
            onClick={() => void run(onProcess)}
            disabled={running}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-ink px-3 py-2.5 font-semibold text-paper hover:bg-ink/90 disabled:bg-mist disabled:text-ink-soft"
          >
            {running && <LoaderCircle aria-hidden className="size-4.5 animate-spin" />}
            Process documents
          </button>
        )}
        {progress && progress.step !== 'idle' && (
          <ol
            className="mt-3 flex flex-col gap-1.5 text-sm"
            aria-live="polite"
            aria-label="Processing steps"
          >
            {STEPS.map((s) => {
              const done = reached(s.key)
              const now = !done && running && s.key === current
              return (
                <li
                  key={s.key}
                  className={`grid grid-cols-[18px_1fr_auto] items-center gap-2 ${done || now ? 'text-ink' : 'text-ink-soft'}`}
                >
                  <span
                    aria-hidden
                    className={`grid size-4 place-items-center rounded-full border ${done ? 'border-ink bg-ink text-paper' : 'border-rule'}`}
                  >
                    {done && <Check className="size-3" />}
                  </span>
                  <span className={now ? 'font-semibold' : ''}>
                    {s.label}
                    <span className="sr-only">
                      {done ? ' (done)' : now ? ' (in progress)' : ''}
                    </span>
                  </span>
                  <span className="tabular-nums text-ink-soft">{counts[s.key]}</span>
                </li>
              )
            })}
          </ol>
        )}
        {running && progress?.current && (
          <p className="mt-2 text-sm text-ink-soft">
            {progress.done} of {progress.total} done · now {progress.current}
          </p>
        )}
        {progress && !running && progress.failed > 0 && (
          <p className="mt-2 text-sm text-danger">
            {progress.failed} could not be read{progress.error ? `: ${progress.error}` : ''}.
          </p>
        )}
        {error && (
          <p role="alert" className="mt-2 text-sm text-danger">
            {error}
          </p>
        )}
      </div>
    </section>
  )
}
