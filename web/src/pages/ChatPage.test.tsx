import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { ChatRoute } from './ChatPage'

vi.mock('../api', () => ({
  isHosted: true,
  isShowcase: false,
  api: { listModels: async () => [], createSession: vi.fn(), attachmentUrl: () => '' },
}))
vi.mock('../hooks/useDocuments', () => ({
  useDocuments: () => ({
    documents: [{ id: 'd', filename: 'a.pdf', status: 'ready', kind: 'pdf', pages: 1, chunks: 1 }],
    refresh: () => {},
  }),
}))
vi.mock('../hooks/useSessions', () => ({ useSessions: () => ({ refresh: () => {} }) }))
vi.mock('../lib/worker', () => ({
  GpuLimitError: class extends Error {},
  waitForWorker: async () => {
    throw new Error('The model is taking too long to start. Try again in a minute.')
  },
}))

beforeAll(() => {
  Element.prototype.scrollIntoView = () => {}
})

test('if the GPU does not start, the question stays in the box with the reason', async () => {
  render(
    <MemoryRouter>
      <Routes>
        <Route path="/" element={<ChatRoute />} />
      </Routes>
    </MemoryRouter>,
  )
  const box = screen.getByRole('textbox', { name: /ask about your documents/i })
  await userEvent.type(box, 'What is the minimum password length?{Enter}')
  expect(await screen.findByDisplayValue('What is the minimum password length?')).toBe(box)
  expect(screen.getAllByText(/taking too long to start/)).toHaveLength(1)
})
