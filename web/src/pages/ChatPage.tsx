import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { api, isShowcase, type Citation, type ModelInfo } from '../api'
import { DEMO_ONLY } from '../api/showcase'
import { ChatBar } from '../components/ChatBar'
import { Answer, Question } from '../components/MessageItem'
import { ModelPicker } from '../components/ModelPicker'
import { ScopePicker } from '../components/ScopePicker'
import { SourceDrawer } from '../components/SourceDrawer'
import { StatePanel } from '../components/StatePanel'
import { useConversation, type Outgoing } from '../hooks/useConversation'
import { useDocuments } from '../hooks/useDocuments'
import { useSessions } from '../hooks/useSessions'
import { isRefusal } from '../lib/refusal'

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
  const { sessions, refresh: refreshSessions } = useSessions()
  const { documents, refresh: refreshDocuments } = useDocuments()
  const conversation = useConversation(sessionId, refreshSessions)
  const [models, setModels] = useState<ModelInfo[] | null>(null)
  const [model, setModel] = useState(() => localStorage.getItem(MODEL_KEY) ?? '')
  const [modelError, setModelError] = useState<string | null>(null)
  const [scope, setScope] = useState<string[]>([])
  const [citation, setCitation] = useState<Citation | null>(null)
  const [scopeError, setScopeError] = useState<string | null>(null)
  const pendingSent = useRef(false)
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
    if (sessionId) api.getScope(sessionId).then(setScope, () => setScope([]))
  }, [sessionId])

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
  }, [conversation.messages, conversation.draft?.answer])

  const scopeRequest = useRef(0)
  const changeScope = useCallback(
    async (ids: string[]) => {
      setScope(ids)
      if (!sessionId) return
      const request = ++scopeRequest.current
      try {
        const saved = await api.setScope(sessionId, ids)
        if (request === scopeRequest.current) setScope(saved) // ignore out-of-order replies
      } catch (e) {
        setScopeError((e as Error).message)
      }
    },
    [sessionId],
  )

  async function addPdfs(files: File[]) {
    const added = await api.uploadDocuments(files)
    refreshDocuments()
    await changeScope([...scope, ...added.map((d) => d.id)])
  }

  async function handleSend(message: Omit<Outgoing, 'model'>) {
    const outgoing: Outgoing = { ...message, ...(model ? { model } : {}) }
    if (sessionId) return send(sessionId, outgoing)
    const session = await api.createSession()
    try {
      if (scope.length) await api.setScope(session.id, scope)
    } catch (e) {
      await api.deleteSession(session.id).catch(() => undefined)
      throw e
    }
    refreshSessions()
    navigate(`/chat/${session.id}`, { state: { pending: outgoing } })
  }

  // The demo opens on the first chat that was recorded (the list shows newest first).
  const firstRecorded = sessions.at(-1)
  if (isShowcase && !sessionId && firstRecorded)
    return <Navigate to={`/chat/${firstRecorded.id}`} replace />

  const { messages, draft, loading, loadError, sendError } = conversation
  const empty = !loading && !loadError && messages.length === 0 && !draft

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-rule bg-paper px-4 py-3 md:px-8">
          <ModelPicker models={models} value={model} onChange={setModel} disabled={isShowcase} />
          <ScopePicker
            documents={documents}
            selected={scope}
            onChange={changeScope}
            disabled={isShowcase}
          />
          {scopeError && (
            <p role="alert" className="w-full text-sm text-danger">
              The documents for this chat could not be saved: {scopeError}
            </p>
          )}
        </div>

        {/* Focusable so keyboard users can scroll a long conversation. */}
        <div
          className="min-h-0 flex-1 overflow-y-auto"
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
          {empty && <EmptyChat modelError={modelError} hasScope={scope.length > 0} />}
          {(messages.length > 0 || draft) && <h1 className="sr-only">Chat</h1>}
          {(messages.length > 0 || draft) && (
            <ol aria-label="Conversation" className="mx-auto max-w-3xl space-y-8 px-4 py-8 md:px-8">
              {messages.map((m) => (
                <li key={m.id} className={m.role === 'user' ? 'pt-4 first:pt-0' : ''}>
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
                      onOpenCitation={setCitation}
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
                  <li>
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
                        {scope.length && !draft.question.image
                          ? 'Searching your documents…'
                          : 'Thinking…'}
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

        <ChatBar
          streaming={Boolean(draft && !draft.done)}
          disabledReason={isShowcase ? DEMO_ONLY : undefined}
          onSend={handleSend}
          onStop={conversation.stop}
          onAddPdfs={addPdfs}
          transcribe={async (audio, filename) => (await api.transcribe(audio, filename)).text}
        />
      </div>
      {citation && (
        <SourceDrawer
          key={`${citation.chunk_id}:${citation.n}`}
          citation={citation}
          onClose={() => setCitation(null)}
        />
      )}
    </div>
  )
}

function EmptyChat({ modelError, hasScope }: { modelError: string | null; hasScope: boolean }) {
  return (
    <div className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-xl font-semibold">Ask about your documents</h1>
      <p className="mt-3 leading-7 text-ink-soft">
        Answers come from models running on this computer. When documents are added to the chat,
        every answer cites the page it came from, and says so when the documents do not contain the
        answer.
      </p>
      <p className="mt-3 leading-7 text-ink-soft">
        {hasScope
          ? 'This chat will answer only from the documents above.'
          : 'Add documents above or attach a PDF below. With no documents, it is a normal chat.'}
      </p>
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
