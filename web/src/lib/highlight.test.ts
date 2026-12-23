import { findPassage } from './highlight'

const PAGE = 'Leave policy\nThe notice period for\nresignation is 30 days.\nOther rules.'

test('finds a flattened passage inside text with line breaks', () => {
  const match = findPassage(PAGE, 'The notice period for resignation is 30 days.')
  expect(match).not.toBeNull()
  expect(PAGE.slice(match!.start, match!.end)).toBe(
    'The notice period for\nresignation is 30 days.',
  )
})

test('returns null when the passage is not on the page', () => {
  expect(findPassage(PAGE, 'Probation is 15 days.')).toBeNull()
  expect(findPassage(PAGE, '   ')).toBeNull()
})
