import {
  AudioLines,
  Image as ImageIcon,
  LoaderCircle,
  Mic,
  Paperclip,
  SendHorizontal,
  Square,
  X,
} from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useRecorder } from '../hooks/useRecorder'

export interface ChatBarProps {
  streaming: boolean
  disabledReason?: string
  /** Rejects if the message could not be sent; the bar then restores what was typed. */
  onSend: (message: { content: string; kind: 'text' | 'voice'; image?: File }) => Promise<void>
  onStop: () => void
  onAddPdfs: (files: File[]) => Promise<void>
  transcribe: (audio: Blob, filename: string) => Promise<string>
}

const ACCEPT = 'application/pdf,image/png,image/jpeg,image/webp,audio/*,.webm,.m4a'

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export function ChatBar({
  streaming,
  disabledReason,
  onSend,
  onStop,
  onAddPdfs,
  transcribe,
}: ChatBarProps) {
  const [text, setText] = useState('')
  const [kind, setKind] = useState<'text' | 'voice'>('text')
  const [image, setImage] = useState<File | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const boxRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const recorder = useRecorder()
  const hintId = useId()
  const disabled = Boolean(disabledReason)
  const canSend = !disabled && !streaming && !busy && text.trim().length > 0

  useEffect(() => {
    const box = boxRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`
  }, [text])

  async function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!canSend) return
    const draft = { text, kind, image }
    setText('')
    setKind('text')
    setImage(null)
    try {
      await onSend({
        content: draft.text.trim(),
        kind: draft.kind,
        ...(draft.image ? { image: draft.image } : {}),
      })
    } catch (e) {
      setText(draft.text)
      setKind(draft.kind)
      setImage(draft.image)
      setError((e as Error).message)
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void submit()
    }
  }

  async function applyTranscript(audio: Blob, filename: string) {
    setBusy('Transcribing…')
    setError(null)
    try {
      const transcript = await transcribe(audio, filename)
      if (!transcript) {
        setError('No speech was recognised. Try again closer to the microphone.')
        return
      }
      setText((current) => (current.trim() ? `${current.trim()} ${transcript}` : transcript))
      setKind('voice')
      boxRef.current?.focus()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function onFiles(files: FileList | null) {
    const list = Array.from(files ?? [])
    if (fileRef.current) fileRef.current.value = ''
    if (!list.length) return
    setError(null)
    const pdfs = list.filter(
      (f) => f.type === 'application/pdf' || f.name.toLowerCase().endsWith('.pdf'),
    )
    const images = list.filter((f) => f.type.startsWith('image/'))
    const audio = list.find(
      (f) => f.type.startsWith('audio/') || /\.(webm|m4a|wav|mp3|ogg|flac)$/i.test(f.name),
    )
    if (pdfs.length) {
      setBusy('Adding your documents…')
      try {
        await onAddPdfs(pdfs)
      } catch (e) {
        setError((e as Error).message)
      } finally {
        setBusy(null)
      }
    }
    if (images[0]) setImage(images[0])
    if (audio) await applyTranscript(audio, audio.name)
  }

  async function toggleRecording() {
    if (recorder.recording) {
      const blob = await recorder.stop()
      if (blob?.size)
        await applyTranscript(blob, `recording.${blob.type.includes('mp4') ? 'm4a' : 'webm'}`)
    } else {
      await recorder.start()
    }
  }

  const status = recorder.error ?? error

  return (
    <form
      onSubmit={submit}
      className="border-t border-rule bg-paper px-4 pb-2 pt-2 md:px-8 md:pb-4 md:pt-3"
    >
      <div className="mx-auto max-w-3xl">
        {(image || kind === 'voice') && (
          <div className="mb-2 flex flex-wrap gap-2 text-sm">
            {image && (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-mist py-1 pl-2 pr-1">
                <ImageIcon aria-hidden className="size-4.5" />
                {image.name}
                <button
                  type="button"
                  onClick={() => setImage(null)}
                  className="grid size-6 place-items-center rounded hover:bg-rule"
                >
                  <X aria-hidden className="size-4.5" />
                  <span className="sr-only">Remove image {image.name}</span>
                </button>
              </span>
            )}
            {kind === 'voice' && (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-mist px-2 py-1">
                <AudioLines aria-hidden className="size-4.5" />
                From your voice. Check it before sending
              </span>
            )}
          </div>
        )}

        <div className="flex items-end gap-1 rounded-xl border border-rule bg-paper p-1 focus-within:border-ink md:gap-2 md:p-2">
          <input
            ref={fileRef}
            id={`${hintId}-file`}
            type="file"
            multiple
            accept={ACCEPT}
            aria-label="Attach a file"
            tabIndex={-1}
            className="sr-only"
            disabled={disabled || streaming}
            onChange={(e) => onFiles(e.target.files)}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={disabled || streaming || Boolean(busy)}
            className="rounded-lg p-2 text-ink-soft hover:bg-mist hover:text-ink disabled:opacity-40"
            title="Attach a PDF, image or audio file"
          >
            <Paperclip aria-hidden className="size-4.5" />
            <span className="sr-only">Attach a PDF, image or audio file</span>
          </button>

          <textarea
            ref={boxRef}
            value={text}
            rows={1}
            maxLength={8000}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={disabled}
            aria-label="Ask about your documents"
            aria-describedby={hintId}
            placeholder={image ? 'Ask about this image…' : 'Ask a question…'}
            className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-1 py-2 leading-6 placeholder:text-sm placeholder:text-ink-soft focus:outline-none md:placeholder:text-base disabled:cursor-not-allowed"
          />

          {recorder.supported && (
            <button
              type="button"
              onClick={toggleRecording}
              disabled={disabled || streaming || Boolean(busy)}
              aria-pressed={recorder.recording}
              className={`flex items-center gap-1.5 rounded-lg p-2 disabled:opacity-40 ${
                recorder.recording
                  ? 'bg-danger text-paper'
                  : 'text-ink-soft hover:bg-mist hover:text-ink'
              }`}
            >
              <Mic aria-hidden className="size-4.5" />
              {recorder.recording && (
                <span className="tabular-nums text-sm font-semibold" aria-hidden>
                  {clock(recorder.seconds)}
                </span>
              )}
              <span className="sr-only">
                {recorder.recording
                  ? `Stop recording (${clock(recorder.seconds)})`
                  : 'Record a question'}
              </span>
            </button>
          )}

          {/* Keys: one reused element would turn from Stop into submit during the click on it. */}
          {streaming ? (
            <button
              key="stop"
              type="button"
              onClick={onStop}
              className="rounded-lg bg-ink p-2 text-paper hover:bg-ink/90"
            >
              <Square aria-hidden className="size-4.5" />
              <span className="sr-only">Stop answer</span>
            </button>
          ) : (
            <button
              key="send"
              type="submit"
              disabled={!canSend}
              className="rounded-lg bg-ink p-2 text-paper hover:bg-ink/90 disabled:bg-rule disabled:text-ink-soft"
            >
              <SendHorizontal aria-hidden className="size-4.5" />
              <span className="sr-only">Send</span>
            </button>
          )}
        </div>

        <p
          id={hintId}
          className={`mt-1.5 flex min-h-5 items-center gap-1.5 text-sm text-ink-soft ${busy || status || disabledReason ? '' : 'max-md:sr-only max-md:min-h-0'}`}
          aria-live="polite"
        >
          {busy ? (
            <>
              <LoaderCircle aria-hidden className="size-4.5 animate-spin" />
              {busy}
            </>
          ) : status ? (
            <span className="text-danger">{status}</span>
          ) : disabledReason ? (
            disabledReason
          ) : (
            'Enter to send, Shift+Enter for a new line'
          )}
        </p>
      </div>
    </form>
  )
}
