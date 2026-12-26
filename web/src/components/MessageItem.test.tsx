import { render, screen } from '@testing-library/react'
import { Answer } from './MessageItem'

const citations = [
  {
    n: 1,
    document_id: 'd1',
    filename: 'policy.pdf',
    page: 4,
    chunk_id: 'd1:4:0',
    text: 'Notice is 30 days.',
  },
]

test('a re-render keeps the same citation button, so focus can return to it', () => {
  const open = vi.fn()
  const props = { content: 'It is 30 days [1].', citations, refused: false, onOpenCitation: open }
  const { rerender } = render(<Answer {...props} />)
  const before = screen.getByRole('button', { name: /source: policy\.pdf, page 4/ })
  rerender(<Answer {...props} />)
  expect(screen.getByRole('button', { name: /source: policy\.pdf, page 4/ })).toBe(before)
})

test('a picture in an answer is not loaded, so a document cannot make the browser call a site', () => {
  const content = 'Notice is 30 days. ![x](https://example.com/p.png?q=secret)'
  const { container } = render(
    <Answer content={content} citations={[]} refused={false} onOpenCitation={() => {}} />,
  )
  expect(screen.getByText(/Notice is 30 days/)).toBeInTheDocument()
  expect(container.querySelector('img')).toBeNull()
})
