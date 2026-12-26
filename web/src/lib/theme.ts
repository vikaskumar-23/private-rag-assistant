export type Theme = 'light' | 'dark'

export const THEME_KEY = 'privaterag-theme'

/** The saved choice if there is one, otherwise the system setting. index.html runs the same
 * rule inline before the page paints, so there is no flash of the wrong theme. */
export function resolveTheme(stored: string | null, prefersDark: boolean): Theme {
  if (stored === 'light' || stored === 'dark') return stored
  return prefersDark ? 'dark' : 'light'
}
