import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { api, isHosted, isShowcase, type Citation, type ModelInfo } from '../api'
import { recordedAnswer, type RecordedQuestion, type ShowcaseFixtures } from '../api/showcase'
import { ChatBar } from '../components/ChatBar'
import { Answer, Question } from '../components/MessageItem'
import { ModelPicker } from '../components/ModelPicker'
import { RecordedAnswer } from '../components/RecordedAnswer'
import { SourceDrawer } from '../components/SourceDrawer'
import { StatePanel } from '../components/StatePanel'
import { useConversation, type Outgoing } from '../hooks/useConversation'
import { useDocuments } from '../hooks/useDocuments'
import { useSessions } from '../hooks/useSessions'
import { chatBlockReason } from '../lib/documents'
import { GpuLimitError, waitForWorker } from '../lib/worker'
import { isRefusal } from '../lib/refusal'

const DEMO_COMPOSER =
  'This is a recording, so typing and the microphone are off here. Click a recorded question above. In the app on your computer both work, and speech becomes text you can edit before sending.'

const MODEL_KEY = 'privaterag.model'

/** Remount per chat so every piece of per-chat state starts fresh. */
export function ChatRoute() {
  const { sessionId } = useParams()
  return <ChatPage key={sessionId ?? 'new'} />
}

function ChatPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const { refresh: refreshSessions } = useSessions()
  const { documents, refresh: refreshDocuments } = useDocuments()
  const conversation = useConversation(sessionId, refreshSessions)
  const [models, setModels] = useState<ModelInfo[] | null>(null)
  const [model, setModel] = useState(() => localStorage.getItem(MODEL_KEY) ?? '')
  const [modelError, setModelError] = useState<string | null>(null)
  const [citation, setCitation] = useState<Citation | null>(null)
  const [citedAnswer, setCitedAnswer] = useState('')
  const [suggestions, setSuggestions] = useState<RecordedQuestion[]>([])
  const [starting, setStarting] = useState<number | null>(null)
  const [startError, setStartError] = useState<string | null>(null)
  // Shown in the status line only for a sample-question click; a typed question goes back into
  // the box, which shows the reason itself.
  const [startErrorInStatus, setStartErrorInStatus] = useState(false)
  const [limitReached, setLimitReached] = useState(false)
  const [fixtures, setFixtures] = useState<ShowcaseFixtures | null>(null)
  const [recorded, setRecorded] = useState<string | null>(null)
  const pendingSent = useRef(false)
  const startRef = useRef<AbortController | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const { send } = conversation

  useEffect(() => {
    api.listModels().then(
      (list) => {
        setModels(list)
        setModel((current) =>
          list.some((m) => m.name === current)
            ? current
            : ((list.find((m) => m.default) ?? list[0])?.name ?? ''),
        )
      },
      (e: Error) => {
        setModels([])
        setModelError(e.message)
      },
    )
  }, [])

  useEffect(() => {
    if (model) localStorage.setItem(MODEL_KEY, model)
  }, [model])

  useEffect(() => {
    if (!isShowcase && !isHosted) return
    void Promise.all([import('../api/showcase'), import('../showcase/fixtures.json')]).then(
      ([showcase, json]) => {
        const loaded = json.default as unknown as ShowcaseFixtures
        setFixtures(loaded)
        setSuggestions(showcase.recordedQuestions(loaded))
      },
    )
  }, [])

  // A first question typed on the new-chat screen arrives here after the session is created.
  // Sent from a timer so StrictMode's mount, unmount, mount cycle in development cannot
  // abort it before it starts.
  useEffect(() => {
    const pending = (location.state as { pending?: Outgoing } | null)?.pending
    if (!sessionId || !pending || pendingSent.current) return
    const timer = window.setTimeout(() => {
      pendingSent.current = true
      navigate(location.pathname, { replace: true, state: null })
      void send(sessionId, pending)
    })
    return () => window.clearTimeout(timer)
  }, [sessionId, location, navigate, send])

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [conversation.messages, conversation.draft?.answer, suggestions.length])

  // Leaving the page also ends the wait for the GPU.
  useEffect(() => () => startRef.current?.abort(), [])

  async function addPdfs(files: File[]) {
    await api.uploadDocuments(files)
    refreshDocuments()
  }

  async function handleSend(message: Omit<Outgoing, 'model'>, fromSuggestion = false) {
    const outgoing: Outgoing = { ...message, ...(model ? { model } : {}) }
    if (isHosted) {
      const { signal } = (startRef.current = new AbortController())
      setStartError(null)
      // A sample question gets its recorded answer at once while the GPU starts.
      setRecorded(fixtures && recordedAnswer(fixtures, message.content) ? message.content : null)
      try {
        setStarting(0)
        await waitForWorker(setStarting, { signal })
        setRecorded(null)
      } catch (e) {
        if (signal.aborted) {
          setRecorded(null)
          if (fromSuggestion) return
          throw new Error('Stopped. The question was not sent.', { cause: e })
        }
        setStartError((e as Error).message)
        setStartErrorInStatus(fromSuggestion)
        setLimitReached(e instanceof GpuLimitError)
        if (!fromSuggestion) throw e // the composer puts the question back and shows why
        return
      } finally {
        setStarting(null)
      }
    }
    if (sessionId) return send(sessionId, outgoing)
    const session = await api.createSession()
    refreshSessions()
    navigate(`/chat/${session.id}`, { state: { pending: outgoing } })
  }

  const { messages, draft, loading, loadError, sendError } = conversation
  const empty = !loading && !loadError && messages.length === 0 && !draft
  const blocked = chatBlockReason(documents)
  const asked = new Set(messages.filter((m) => m.role === 'user').map((m) => m.content))
  const remaining = suggestions.filter((s) => !asked.has(s.content))
  const recordedReply = recorded && fixtures ? recordedAnswer(fixtures, recorded) : null

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-rule bg-paper px-4 py-3 md:px-8">
          <ModelPicker models={models} value={model} onChange={setModel} disabled={isShowcase} />
        </div>

        {/* Focusable so keyboard users can scroll a long conversation. */}
        <div
          className="relative min-h-0 flex-1 overflow-y-auto"
          role="region"
          aria-label="Conversation"
          tabIndex={0}
        >
          {loading && <StatePanel kind="loading" title="Loading the conversation…" />}
          {loadError && (
            <StatePanel kind="error" title="This chat could not be loaded">
              {loadError}
            </StatePanel>
          )}
          {empty && <EmptyChat modelError={modelError} blocked={blocked} />}
          {(messages.length > 0 || draft) && <h1 className="sr-only">Chat</h1>}
          {(messages.length > 0 || draft) && (
            <ol aria-label="Conversation" className="mx-auto max-w-3xl space-y-8 px-4 py-8 md:px-8">
              {messages.map((m) => (
                <li
                  key={m.id}
                  className={m.role === 'user' ? 'pt-4 first:pt-0' : ''}
                  data-answer={m.role === 'assistant' ? 'live' : undefined}
                  data-state={m.role === 'assistant' ? 'done' : undefined}
                >
                  {m.role === 'user' ? (
                    <Question
                      content={m.content}
                      kind={m.kind}
                      imageUrl={m.attachment_path ? api.attachmentUrl(m.attachment_path) : null}
                    />
                  ) : (
                    <Answer
                      content={m.content}
                      citations={m.citations ?? []}
                      refused={isRefusal(m.content)}
                      onOpenCitation={(c) => {
                        setCitedAnswer(m.content)
                        setCitation(c)
                      }}
                    />
                  )}
                </li>
              ))}
              {draft && (
                <>
                  <li className="pt-4 first:pt-0">
                    <Question
                      content={draft.question.content}
                      kind={draft.question.image ? 'image' : draft.question.kind}
                      imageUrl={draft.imageUrl}
                    />
                  </li>
                  <li data-answer="live" data-state={draft.done ? 'done' : 'streaming'}>
                    {draft.answer ? (
                      <Answer
                        content={draft.answer}
                        citations={draft.citations}
                        refused={draft.refused}
                        streaming={!draft.done}
                        onOpenCitation={setCitation}
                      />
                    ) : (
                      <p role="status" className="text-ink-soft">
                        {draft.question.image
                          ? 'Looking at the image…'
                          : 'Searching your documents…'}
                      </p>
                    )}
                  </li>
                </>
              )}
              {sendError && (
                <li
                  role="alert"
                  className="rounded-lg border border-danger/40 bg-paper px-4 py-3 text-danger"
                >
                  {sendError}
                </li>
              )}
            </ol>
          )}
          <div ref={endRef} />
        </div>

        {!blocked && remaining.length > 0 && !draft && (
          <div className="mx-auto w-full max-w-3xl px-4 pt-3 md:px-8">
            <h2 className="mb-2 text-sm font-semibold text-ink-soft">
              {isHosted ? 'Sample questions' : 'Recorded questions'}
            </h2>
            <ul className="flex flex-wrap gap-2">
              {remaining.map((s) => (
                <li key={s.content}>
                  <button
                    type="button"
                    onClick={() =>
                      void handleSend(
                        { content: s.content, kind: s.kind === 'voice' ? 'voice' : 'text' },
                        true,
                      )
                    }
                    className="rounded-full border border-rule bg-paper px-3 py-1.5 text-left text-sm hover:border-ink-soft"
                  >
                    {s.content}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {(starting !== null || (startError && startErrorInStatus)) && (
          <p
            role="status"
            className={`mx-auto w-full max-w-3xl px-4 pt-3 text-sm md:px-8 ${startError ? 'text-danger' : 'text-ink-soft'}`}
          >
            {startError ??
              `Starting the model on a rented GPU. After a quiet spell this takes about 35 seconds, then the answer a few more (measured: 35 s, then 4 s); ${starting} s so far.`}
          </p>
        )}
        {recorded && recordedReply && fixtures && (starting !== null || startError) && (
          <RecordedAnswer
            question={recorded}
            answer={recordedReply.answer}
            citations={recordedReply.citations}
            recordedAt={fixtures.recorded_at}
            liveReturnsAt={limitReached ? '5:30 am India time (midnight UTC)' : undefined}
            onOpenCitation={(c) => {
              setCitedAnswer(recordedReply.answer)
              setCitation(c)
            }}
          />
        )}
        <ChatBar
          streaming={Boolean(draft && !draft.done) || starting !== null}
          disabledReason={blocked ?? (isShowcase ? DEMO_COMPOSER : undefined)}
          onSend={handleSend}
          onStop={() => {
            startRef.current?.abort()
            conversation.stop()
          }}
          onAddPdfs={addPdfs}
          transcribe={async (audio, filename) => (await api.transcribe(audio, filename)).text}
        />
      </div>
      {citation && (
        <SourceDrawer
          key={`${citation.chunk_id}:${citation.n}`}
          citation={citation}
          answer={citedAnswer}
          onClose={() => setCitation(null)}
        />
      )}
    </div>
  )
}

function EmptyChat({ modelError, blocked }: { modelError: string | null; blocked: string | null }) {
  return (
    <div className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-xl font-semibold">Chat with your documents</h1>
      <p className="mt-3 leading-7 text-ink-soft">
        Ask a question by typing or speaking. Every answer cites the page it came from; click a
        citation to see the passage. If your documents don&apos;t say, it tells you instead of
        guessing.
        {isHosted
          ? ' This copy runs on rented servers; only your account sees your documents.'
          : isShowcase
            ? ''
            : ' Everything runs on this computer.'}
      </p>
      {isShowcase && (
        <p className="mt-3 leading-7">
          This is a recording with three sample documents. Press{' '}
          <strong className="font-semibold">Process documents</strong> in the documents panel (on a
          phone, behind the menu button), then pick one of the recorded questions. The real app runs
          on your own computer.
        </p>
      )}
      {blocked && !isShowcase && (
        <p className="mt-6 rounded-lg border border-rule bg-paper px-4 py-3">
          <strong className="font-semibold">Not ready yet. </strong>
          {blocked}
        </p>
      )}
      {modelError && (
        <p
          role="alert"
          className="mt-6 rounded-lg border border-danger/40 bg-paper px-4 py-3 text-danger"
        >
          {modelError}
        </p>
      )}
    </div>
  )
}
