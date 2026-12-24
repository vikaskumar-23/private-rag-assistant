import { Menu, X } from 'lucide-react'
import { useState } from 'react'
import { Outlet, useLocation } from 'react-router'
import { isShowcase } from '../api'
import { SessionsProvider } from '../hooks/useSessions'
import { Logo } from './Logo'
import { ShowcaseBanner } from './ShowcaseBanner'
import { Sidebar } from './Sidebar'

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const [lastPath, setLastPath] = useState(pathname)
  if (pathname !== lastPath) {
    setLastPath(pathname)
    setMenuOpen(false)
  }

  return (
    <SessionsProvider>
      <div className="flex h-dvh flex-col">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-paper focus:px-3 focus:py-2"
        >
          Skip to content
        </a>
        {isShowcase && <ShowcaseBanner />}
        <header className="flex items-center gap-3 border-b border-rule bg-paper px-4 py-2 md:hidden">
          <button
            type="button"
            onClick={() => setMenuOpen((open) => !open)}
            aria-expanded={menuOpen}
            aria-controls="sidebar"
            className="rounded p-2 hover:bg-mist"
          >
            {menuOpen ? (
              <X aria-hidden className="size-4.5" />
            ) : (
              <Menu aria-hidden className="size-4.5" />
            )}
            <span className="sr-only">{menuOpen ? 'Close menu' : 'Open menu'}</span>
          </button>
          <Logo className="size-6" />
          <span className="font-semibold">PrivateRAG</span>
        </header>
        <div className="relative flex min-h-0 flex-1">
          <Sidebar open={menuOpen} />
          <main id="main" className="flex min-w-0 flex-1 flex-col">
            <Outlet />
          </main>
        </div>
      </div>
    </SessionsProvider>
  )
}
