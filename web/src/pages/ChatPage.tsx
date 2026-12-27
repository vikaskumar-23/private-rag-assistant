import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { api, isHosted, isShowcase, type Citation, type ModelInfo } from '../api'
import { currentUser } from '../api/session'
import type { RecordedQuestion, ShowcaseFixtures } from '../api/showcase'
import { ChatBar } from '../components/ChatBar'
import { Answer, Question } from '../components/MessageItem'
import { ModelPicker } from '../components/ModelPicker'
import { SourceDrawer } from '../components/SourceDrawer'
import { StatePanel } from '../components/StatePanel'
import { useConversation, type Outgoing } from '../hooks/useConversation'
import { useDocuments } from '../hooks/useDocuments'
import { useFollowEnd } from '../hooks/useFollowEnd'
import { useSessions } from '../hooks/useSessions'
import { chatBlockReason } from '../lib/documents'
import { waitForWorker } from '../lib/worker'
import { isRefusal } from '../lib/refusal'

const DEMO_COMPOSER =
  'Typing and the microphone are off in this recording. Click a recorded question above.'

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
  // The question from the moment it is asked until its answer starts (it waits for the GPU, or
  // for the new chat to be made).
  const [asking, setAsking] = useState<{ question: Outgoing; imageUrl: string | null } | null>(
    () => {
      const pending = (location.state as { pending?: Outgoing } | null)?.pending
      return pending ? { question: pending, imageUrl: null } : null
    },
  )
  const pendingSent = useRef(false)
  const startRef = useRef<AbortController | null>(null)
  const questionRef = useRef<HTMLLIElement>(null)
  const { regionRef, contentRef, endRef, onScroll, showQuestion } = useFollowEnd()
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
    if (!isShowcase) return
    void Promise.all([import('../api/showcase'), import('../showcase/fixtures.json')]).then(
      ([showcase, json]) =>
        setSuggestions(showcase.recordedQuestions(json.default as unknown as ShowcaseFixtures)),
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
      setAsking(null)
      void send(sessionId, pending)
    })
    return () => window.clearTimeout(timer)
  }, [sessionId, location, navigate, send])

  // Once per question: the object stays the same from asking to answer.
  const current = conversation.draft?.question ?? asking?.question
  useLayoutEffect(() => {
    if (current && questionRef.current) showQuestion(questionRef.current)
  }, [current, showQuestion])

  useEffect(() => {
    const url = asking?.imageUrl
    return () => {
      if (url) URL.revokeObjectURL(url)
    }
  }, [asking])

  // Leaving the page also ends the wait for the GPU.
  useEffect(() => () => startRef.current?.abort(), [])

  async function addPdfs(files: File[]) {
    await api.uploadDocuments(files)
    refreshDocuments()
  }

  async function handleSend(message: Omit<Outgoing, 'model'>) {
    const question: Outgoing = { ...message, ...(model ? { model } : {}) }
    const { signal } = (startRef.current = new AbortController())
    setAsking({ question, imageUrl: message.image ? URL.createObjectURL(message.image) : null })
    try {
      if (isHosted) {
        setStarting(0)
        await waitForWorker(setStarting, { signal })
      }
      if (!sessionId) {
        const session = await api.createSession()
        signal.throwIfAborted()
        refreshSessions()
        navigate(`/chat/${session.id}`, { state: { pending: question } })
        return
      }
    } catch (e) {
      setAsking(null)
      // The composer puts the question back and shows why.
      throw signal.aborted ? new Error('Stopped. The question was not sent.', { cause: e }) : e
    } finally {
      setStarting(null)
    }
    setAsking(null)
    return send(sessionId, question)
  }

  const { messages, draft, loading, loadError, sendError } = conversation
  const blocked = chatBlockReason(documents)
  const asked = new Set(messages.filter((m) => m.role === 'user').map((m) => m.content))
  const remaining = suggestions.filter((s) => !asked.has(s.content))
  const shown = draft ?? asking
  const empty = !loading && !loadError && messages.length === 0 && !shown

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        {/* The recording and the hosted copy leave nothing to choose. */}
        {!isShowcase && models && models.length !== 1 && (
          <div className="border-b border-rule bg-paper px-4 py-1.5 keyboard-open:hidden md:px-8 md:py-3">
            <ModelPicker models={models} value={model} onChange={setModel} />
          </div>
        )}

        {/* Focusable so keyboard users can scroll a long conversation. */}
        <div
          className="relative min-h-0 flex-1 overflow-y-auto"
          role="region"
          aria-label="Conversation"
          tabIndex={0}
          ref={regionRef}
          onScroll={onScroll}
        >
          <div ref={contentRef}>
            {loading && !shown && <StatePanel kind="loading" title="Loading the conversation…" />}
            {loadError && (
              <StatePanel kind="error" title="This chat could not be loaded">
                {loadError}
              </StatePanel>
            )}
            {empty && <EmptyChat modelError={modelError} blocked={blocked !== null} />}
            {(messages.length > 0 || shown) && <h1 className="sr-only">Chat</h1>}
            {(messages.length > 0 || shown) && (
              <ol
                aria-label="Conversation"
                className="mx-auto max-w-3xl space-y-8 px-4 py-8 md:px-8"
              >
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
                {shown && (
                  <li ref={questionRef} className="pt-4 first:pt-0">
                    <Question
                      content={shown.question.content}
                      kind={shown.question.image ? 'image' : shown.question.kind}
                      imageUrl={shown.imageUrl}
                    />
                  </li>
                )}
                {starting !== null && (
                  <li>
                    <p role="status" className="text-sm text-ink-soft">
                      Starting the model on a rented GPU: about 35 s, then about 4 s for the answer.{' '}
                      {starting} s so far.
                    </p>
                  </li>
                )}
                {draft && (
                  <li data-answer="live" data-state={draft.done ? 'done' : 'streaming'}>
                    {draft.answer ? (
                      <Answer
                        content={draft.answer}
                        citations={draft.citations}
                        refused={draft.refused}
                        streaming={!draft.done}
                        onOpenCitation={setCitation}
                      />
                    ) : draft.done ? null : (
                      <p role="status" className="text-ink-soft">
                        {draft.question.image
                          ? 'Looking at the image…'
                          : 'Searching your documents…'}
                      </p>
                    )}
                  </li>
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
            {!blocked && remaining.length > 0 && !draft && !asking ? (
              <div className="mx-auto w-full max-w-3xl px-4 pb-8 md:px-8">
                {/* A conversation's view ends here, so the heading shows there is more below. An
                    empty chat has no end to follow: it starts at the top. */}
                <div ref={empty ? null : endRef}>
                  <h2 className="mb-2 text-sm font-semibold text-ink-soft">Recorded questions</h2>
                </div>
                <ul className="flex flex-wrap gap-2">
                  {remaining.map((s) => (
                    <li key={s.content}>
                      <button
                        type="button"
                        onClick={() => {
                          // The clicked button goes away; keep the focus in the conversation.
                          regionRef.current?.focus({ preventScroll: true })
                          void handleSend({
                            content: s.content,
                            kind: s.kind === 'voice' ? 'voice' : 'text',
                          })
                        }}
                        className="rounded-full border border-rule bg-paper px-3 py-1.5 text-left text-sm hover:border-ink-soft"
                      >
                        {s.content}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <div ref={empty ? null : endRef} />
            )}
          </div>
        </div>

        <ChatBar
          streaming={asking !== null || Boolean(draft && !draft.done)}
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

function EmptyChat({ modelError, blocked }: { modelError: string | null; blocked: boolean }) {
  return (
    <div className="mx-auto max-w-xl px-6 py-8 md:py-16">
      <h1 className="text-xl font-semibold">Chat with your documents</h1>
      <p className="mt-3 leading-7 text-ink-soft">
        Type or speak a question. Every answer cites its page; click a citation to see the passage.
        If your documents don&apos;t say, it tells you instead of guessing.
      </p>
      {isShowcase && blocked && (
        <p className="mt-3 leading-7">
          Press <strong className="font-semibold">Process documents</strong> in the documents panel
          (on a phone, behind the menu button), then pick a recorded question.
        </p>
      )}
      {isHosted && !currentUser() && (
        <p className="mt-3 leading-7">
          Try the samples: PostgreSQL 17 backups, US tax on employee benefits (IRS) and password
          rules (NIST).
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
