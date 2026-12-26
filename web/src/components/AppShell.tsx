import { Menu, X } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { isHosted, isShowcase } from '../api'
import { DocumentsProvider } from '../hooks/useDocuments'
import { SessionsProvider } from '../hooks/useSessions'
import { Logo } from './Logo'
import { AccountMenu } from './AccountMenu'
import { ShowcaseBanner } from './ShowcaseBanner'
import { Sidebar } from './Sidebar'
import { ThemeToggle } from './ThemeToggle'

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-2 py-2 sm:px-3 ${isActive ? 'bg-mist font-semibold text-ink' : 'text-ink-soft hover:bg-mist hover:text-ink'}`

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const [lastPath, setLastPath] = useState(pathname)
  if (pathname !== lastPath) {
    setLastPath(pathname)
    setMenuOpen(false)
  }
  const onChat = !pathname.startsWith('/experiments')

  return (
    <SessionsProvider>
      <DocumentsProvider>
        <div className="flex h-dvh flex-col">
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-paper focus:px-3 focus:py-2"
          >
            Skip to content
          </a>
          {isShowcase && <ShowcaseBanner />}
          <header className="flex items-center gap-1 border-b border-rule bg-paper px-2 py-1.5 sm:gap-2 sm:px-3 md:gap-4 md:px-4">
            {onChat && (
              <button
                type="button"
                onClick={() => setMenuOpen((open) => !open)}
                aria-expanded={menuOpen}
                aria-controls="sidebar"
                className="grid size-11 place-items-center rounded-lg hover:bg-mist md:hidden"
              >
                {menuOpen ? (
                  <X aria-hidden className="size-4.5" />
                ) : (
                  <Menu aria-hidden className="size-4.5" />
                )}
                <span className="sr-only">
                  {menuOpen ? 'Close documents' : 'Documents and chats'}
                </span>
              </button>
            )}
            {/* The narrowest phones (320 px) have no room for the logo beside the menu button. */}
            <span
              className={`flex items-center gap-2 font-semibold ${onChat ? 'max-[359px]:hidden' : ''}`}
            >
              <Logo className="size-6" />
              <span className="hidden sm:inline">PrivateRAG</span>
            </span>
            <nav aria-label="Sections" className="flex gap-1 md:ml-4">
              <NavLink to="/" className={() => tabClass({ isActive: onChat })}>
                Chat
              </NavLink>
              <NavLink to="/experiments" className={tabClass}>
                Experiments
              </NavLink>
            </nav>
            <div className="ml-auto flex items-center gap-1">
              {isHosted && <AccountMenu onChange={() => window.location.assign('/')} />}
              <ThemeToggle />
            </div>
          </header>
          <div className="relative flex min-h-0 flex-1">
            {onChat && <Sidebar open={menuOpen} />}
            <main id="main" className="flex min-w-0 flex-1 flex-col">
              <Outlet />
            </main>
          </div>
        </div>
      </DocumentsProvider>
    </SessionsProvider>
  )
}
