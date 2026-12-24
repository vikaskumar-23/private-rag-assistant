import { fireEvent, render, screen } from '@testing-library/react'
import { THEME_KEY } from '../lib/theme'
import { ThemeToggle } from './ThemeToggle'

function mockSystem(dark: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: dark,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia
}

beforeEach(() => {
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

test('follows the system until the visitor chooses, then remembers the choice', () => {
  mockSystem(true)
  render(<ThemeToggle />)
  expect(document.documentElement.dataset.theme).toBe('dark')

  fireEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(localStorage.getItem(THEME_KEY)).toBe('light')
  expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument()
})
