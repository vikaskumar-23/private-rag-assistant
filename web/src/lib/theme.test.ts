import { resolveTheme } from './theme'

test('a saved choice wins over the system setting', () => {
  expect(resolveTheme('light', true)).toBe('light')
  expect(resolveTheme('dark', false)).toBe('dark')
})

test('without a valid saved choice the system setting decides', () => {
  expect(resolveTheme(null, true)).toBe('dark')
  expect(resolveTheme(null, false)).toBe('light')
  expect(resolveTheme('purple', true)).toBe('dark')
})
