import { BarChart3, Files, MessageSquarePlus, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router'
import { api, isShowcase } from '../api'
import { useSessions } from '../hooks/useSessions'
import { groupByDay } from '../lib/format'
import { Logo } from './Logo'
import { ThemeToggle } from './ThemeToggle'

const navClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-2.5 rounded-md px-3 py-2 ${
    isActive
      ? 'bg-paper font-semibold shadow-[inset_3px_0_0_var(--color-ink)]'
      : 'hover:bg-paper/70'
  }`

export function Sidebar({ open }: { open: boolean }) {
  const { sessions, error, remove } = useSessions()
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [ollamaUp, setOllamaUp] = useState<boolean | null>(null)

  useEffect(() => {
    if (isShowcase) return
    api.health().then(
      (h) => setOllamaUp(h.ollama),
      () => setOllamaUp(false),
    )
  }, [])

  async function handleDelete(id: string, title: string) {
    if (!window.confirm(`Delete the chat "${title}"? This cannot be undone.`)) return
    await remove(id)
    if (id === sessionId) navigate('/')
  }

  return (
    <nav
      id="sidebar"
      aria-label="Chats and pages"
      className={`${open ? 'flex' : 'hidden'} absolute inset-0 z-30 flex-col bg-mist md:static md:flex md:w-72 md:shrink-0 md:border-r md:border-rule`}
    >
      <div className="hidden items-center gap-2.5 px-5 pb-3 pt-5 md:flex">
        <Logo />
        <span className="text-lg font-semibold">PrivateRAG</span>
      </div>

      <div className="px-3 pt-3 md:pt-1">
        <NavLink
          to="/"
          end
          className="flex items-center justify-center gap-2 rounded-lg bg-ink px-3 py-2.5 font-semibold text-paper hover:bg-ink/90"
        >
          <MessageSquarePlus aria-hidden className="size-4.5" />
          New chat
        </NavLink>
      </div>

      <div className="mt-4 min-h-0 flex-1 overflow-y-auto px-3">
        {error && <p className="px-3 text-sm text-danger">Chats could not be loaded: {error}</p>}
        {!error && sessions.length === 0 && (
          <p className="px-3 text-sm text-ink-soft">Your chats will appear here</p>
        )}
        {groupByDay(sessions).map((group) => (
          <section key={group.label} className="mb-4" aria-label={group.label}>
            <h2 className="px-3 pb-1 text-sm text-ink-soft">{group.label}</h2>
            <ul>
              {group.items.map((s) => (
                <li key={s.id} className="group relative">
                  <NavLink
                    to={`/chat/${s.id}`}
                    className={({ isActive }) =>
                      `block truncate rounded-md py-2 pl-3 pr-9 text-base ${
                        isActive ? 'bg-paper font-semibold' : 'hover:bg-paper/70'
                      }`
                    }
                  >
                    {s.title}
                  </NavLink>
                  {!isShowcase && (
                    <button
                      type="button"
                      onClick={() => handleDelete(s.id, s.title)}
                      className="absolute right-1 top-1/2 -translate-y-1/2 rounded p-1.5 text-ink-soft hover:bg-mist hover:text-danger focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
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
      </div>

      <div className="space-y-1 border-t border-rule px-3 py-3">
        <NavLink to="/documents" className={navClass}>
          <Files aria-hidden className="size-4.5" />
          Documents
        </NavLink>
        <NavLink to="/results" className={navClass}>
          <BarChart3 aria-hidden className="size-4.5" />
          Results
        </NavLink>
        <div className="flex justify-end">
          <ThemeToggle />
        </div>
        {!isShowcase && ollamaUp !== null && (
          <p className="flex items-center gap-2 px-3 pt-2 text-sm text-ink-soft">
            <span
              aria-hidden
              className={`size-2 rounded-full ${ollamaUp ? 'bg-ink' : 'bg-danger'}`}
            />
            {ollamaUp ? 'Models running on this machine' : 'Ollama is not running'}
          </p>
        )}
      </div>
    </nav>
  )
}
