import { SendHorizontal, Square } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'

export interface ChatBarProps {
  streaming: boolean
  disabledReason?: string
  /** Rejects if the message could not be sent; the bar then restores what was typed. */
  onSend: (message: { content: string; kind: 'text' }) => Promise<void>
  onStop: () => void
}

/** Step 03: typing only. Attaching files arrives in step 05, the microphone in step 08. */
export function ChatBar({ streaming, disabledReason, onSend, onStop }: ChatBarProps) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const boxRef = useRef<HTMLTextAreaElement>(null)
  const hintId = useId()
  const disabled = Boolean(disabledReason)
  const canSend = !disabled && !streaming && text.trim().length > 0

  useEffect(() => {
    const box = boxRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`
  }, [text])

  async function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!canSend) return
    const draft = text
    setText('')
    try {
      await onSend({ content: draft.trim(), kind: 'text' })
    } catch (e) {
      setText(draft)
      setError((e as Error).message)
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void submit()
    }
  }

  return (
    <form
      onSubmit={submit}
      className="border-t border-rule bg-paper px-4 pb-2 pt-2 md:px-8 md:pb-4 md:pt-3"
    >
      <div className="mx-auto max-w-3xl">
        <div className="flex items-end gap-1 rounded-xl border border-rule bg-paper p-1 focus-within:border-ink md:gap-2 md:p-2">
          <textarea
            ref={boxRef}
            value={text}
            rows={1}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={disabled}
            aria-label="Ask about your documents"
            aria-describedby={hintId}
            placeholder="Ask a question…"
            className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-1 py-2 leading-6 placeholder:text-sm placeholder:text-ink-soft focus:outline-none md:placeholder:text-base disabled:cursor-not-allowed"
          />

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
          className={`mt-1.5 flex min-h-5 items-center gap-1.5 text-sm text-ink-soft ${error || disabledReason ? '' : 'max-md:sr-only max-md:min-h-0'}`}
          aria-live="polite"
        >
          {error ? (
            <span className="text-danger">{error}</span>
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
