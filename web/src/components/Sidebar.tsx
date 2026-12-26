import { MessageSquarePlus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router'
import { api, isHosted, isShowcase } from '../api'
import { currentUser } from '../api/session'
import { useDocuments } from '../hooks/useDocuments'
import { useSessions } from '../hooks/useSessions'
import { groupByDay } from '../lib/format'
import { AccountDetails } from './AccountMenu'
import { DocumentsPanel } from './DocumentsPanel'

/** Left panel: your documents first, then the earlier chats, kept quiet. */
export function Sidebar({ open }: { open: boolean }) {
  const { sessions, error, remove } = useSessions()
  const docs = useDocuments()
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [ollamaUp, setOllamaUp] = useState<boolean | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  useEffect(() => {
    if (isShowcase) return
    api.health().then(
      (h) => setOllamaUp(h.ollama),
      () => setOllamaUp(false),
    )
  }, [])

  async function handleDelete(id: string, title: string) {
    if (!window.confirm(`Delete the chat "${title}"? This cannot be undone.`)) return
    setDeleteError(null)
    try {
      await remove(id)
    } catch (e) {
      setDeleteError((e as Error).message)
      return
    }
    if (id === sessionId) navigate('/')
  }

  return (
    <aside
      id="sidebar"
      aria-label="Documents and chats"
      className={`${open ? 'flex' : 'hidden'} absolute inset-0 z-30 flex-col overflow-y-auto bg-paper md:relative md:inset-auto md:flex md:w-80 md:shrink-0 md:border-r md:border-rule`}
    >
      <DocumentsPanel
        documents={docs.documents}
        progress={docs.progress}
        onProcess={docs.process}
        onUpload={async (files) => {
          await api.uploadDocuments(files)
          docs.refresh()
        }}
        onRemove={async (d) => {
          await api.deleteDocument(d.id)
          docs.refresh()
        }}
        demoReason={
          isShowcase
            ? 'Sample documents are already added in this demo.'
            : isHosted && !currentUser()
              ? 'Sign in to add your own files. You can ask about the samples without an account.'
              : undefined
        }
      />
      {docs.error && (
        <p className="px-4 text-sm text-danger">Documents could not be loaded: {docs.error}</p>
      )}

      <section aria-labelledby="chats-heading" className="mt-2 border-t border-rule px-4 py-4">
        <div className="flex items-center justify-between">
          <h2 id="chats-heading" className="text-sm font-semibold text-ink-soft">
            Chats
          </h2>
          <NavLink
            to="/"
            end
            className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-sm hover:bg-mist"
          >
            <MessageSquarePlus aria-hidden className="size-4.5" />
            New chat
          </NavLink>
        </div>
        {error && <p className="mt-2 text-sm text-danger">Chats could not be loaded: {error}</p>}
        {deleteError && (
          <p role="alert" className="mt-2 text-sm text-danger">
            The chat was not deleted: {deleteError}
          </p>
        )}
        {!error && sessions.length === 0 && (
          <p className="mt-2 text-sm text-ink-soft">Earlier chats will appear here</p>
        )}
        {groupByDay(sessions).map((group) => (
          <section key={group.label} className="mt-3" aria-label={group.label}>
            <h3 className="pb-1 text-sm text-ink-soft">{group.label}</h3>
            <ul>
              {group.items.map((s) => (
                <li key={s.id} className="group relative">
                  <NavLink
                    to={`/chat/${s.id}`}
                    className={({ isActive }) =>
                      `block truncate rounded-md py-1.5 pl-2 pr-9 text-sm ${
                        isActive ? 'bg-mist font-semibold' : 'hover:bg-mist'
                      }`
                    }
                  >
                    {s.title}
                  </NavLink>
                  {!isShowcase && (
                    <button
                      type="button"
                      onClick={() => handleDelete(s.id, s.title)}
                      className="absolute right-1 top-1/2 -translate-y-1/2 rounded p-1.5 text-ink-soft hover:text-danger focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                    >
                      <Trash2 aria-hidden className="size-4.5" />
                      <span className="sr-only">Delete chat {s.title}</span>
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </section>

      {isHosted && currentUser() && (
        <div className="mt-auto flex items-center justify-between gap-2 border-t border-rule px-4 py-2 text-sm lg:hidden">
          <AccountDetails onDone={() => window.location.assign('/')} />
        </div>
      )}

      {!isShowcase && !isHosted && ollamaUp !== null && (
        <p className="mt-auto flex items-center gap-2 border-t border-rule px-4 py-3 text-sm text-ink-soft">
          <span
            aria-hidden
            className={`size-2 rounded-full ${ollamaUp ? 'bg-ink' : 'bg-danger'}`}
          />
          {ollamaUp ? 'Models running on this computer' : 'Ollama is not running'}
        </p>
      )}
    </aside>
  )
}
