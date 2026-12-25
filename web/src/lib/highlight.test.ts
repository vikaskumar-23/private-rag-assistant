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

test('the sentence that shares most words with the answer is the strongest', async () => {
  const { strongestSentence } = await import('./highlight')
  const passage =
    'A rationale is given. Passwords must be at least 15 characters long. Other rules apply.'
  const span = strongestSentence(passage, 'Passwords must be a minimum of 15 characters [1].')
  expect(span && passage.slice(span.start, span.end)).toBe(
    'Passwords must be at least 15 characters long.',
  )
  expect(strongestSentence(passage, 'nothing in common')).toBeNull()
})
