import { Moon, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { resolveTheme, THEME_KEY, type Theme } from '../lib/theme'

const systemDark = () => window.matchMedia('(prefers-color-scheme: dark)')

/** Light/dark switch. Until the visitor picks one, the theme follows the system setting live. */
export function ThemeToggle({ className = '' }: { className?: string }) {
  const [theme, setTheme] = useState<Theme>(() =>
    resolveTheme(localStorage.getItem(THEME_KEY), systemDark().matches),
  )

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  useEffect(() => {
    const query = systemDark()
    const follow = (e: MediaQueryListEvent) => {
      if (!localStorage.getItem(THEME_KEY)) setTheme(e.matches ? 'dark' : 'light')
    }
    query.addEventListener('change', follow)
    return () => query.removeEventListener('change', follow)
  }, [])

  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      className={`inline-grid size-11 place-items-center rounded-lg text-ink-soft hover:bg-mist hover:text-ink ${className}`}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
      onClick={() => {
        localStorage.setItem(THEME_KEY, next)
        setTheme(next)
      }}
    >
      {theme === 'dark' ? (
        <Sun className="size-4.5" aria-hidden="true" />
      ) : (
        <Moon className="size-4.5" aria-hidden="true" />
      )}
    </button>
  )
}
