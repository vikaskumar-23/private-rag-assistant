import { linkCitations } from './citations'

test('turns valid markers into citation links', () => {
  expect(linkCitations('Thirty days [1], or 15 [2].', new Set([1, 2]))).toBe(
    'Thirty days [1](#cite-1), or 15 [2](#cite-2).',
  )
})

test('splits grouped markers and leaves unknown numbers as text', () => {
  expect(linkCitations('See [1, 3] and [7].', new Set([1, 3]))).toBe(
    'See [1](#cite-1)[3](#cite-3) and [7].',
  )
})

test('keeps a group as text when none of its numbers are known', () => {
  expect(linkCitations('Values [4, 5]', new Set([1]))).toBe('Values [4, 5]')
})
