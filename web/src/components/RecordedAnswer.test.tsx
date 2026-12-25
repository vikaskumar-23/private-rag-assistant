import { render, screen } from '@testing-library/react'
import { RecordedAnswer } from './RecordedAnswer'

test('a recorded answer says it is recorded, when, and that the live one will replace it', () => {
  render(
    <RecordedAnswer
      question="How long must passwords be?"
      answer="At least 15 characters."
      citations={[]}
      recordedAt="2026-12-24T01:33:31+00:00"
      onOpenCitation={() => {}}
    />,
  )
  const card = screen.getByRole('region', { name: /recorded answer/i })
  expect(card).toHaveTextContent('24 Dec 2026')
  expect(card).toHaveTextContent(/live answer/i)
  expect(card).toHaveTextContent('At least 15 characters.')
})

test('past the daily GPU limit it says when live answers return, and is marked for scripts', () => {
  render(
    <RecordedAnswer
      question="Q"
      answer="A"
      citations={[]}
      recordedAt="2026-12-24T01:33:31+00:00"
      liveReturnsAt="5:30 am India time"
      onOpenCitation={() => {}}
    />,
  )
  const card = screen.getByRole('region', { name: /recorded answer/i })
  expect(card).toHaveTextContent(/live answers return at 5:30 am India time/i)
  expect(card).not.toHaveTextContent(/replaces it/)
  expect(card).toHaveAttribute('data-answer', 'recorded')
})
