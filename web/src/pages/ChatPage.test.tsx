import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { api } from '../api'
import { waitForWorker } from '../lib/worker'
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
  waitForWorker: vi.fn(),
}))

beforeAll(() => {
  Element.prototype.scrollIntoView = () => {}
})

const page = (
  <MemoryRouter>
    <Routes>
      <Route path="/" element={<ChatRoute />} />
    </Routes>
  </MemoryRouter>
)
const question = 'What is the minimum password length?'
const box = () => screen.getByRole('textbox', { name: /ask about your documents/i })

/** The GPU never gets ready; the wait ends only when it is told to. */
function neverReady() {
  vi.mocked(waitForWorker).mockImplementation(
    (_, options) =>
      new Promise((_resolve, reject) =>
        options?.signal?.addEventListener('abort', () => reject(new Error('aborted'))),
      ),
  )
}

test('if the GPU does not start, the question stays in the box with the reason', async () => {
  vi.mocked(waitForWorker).mockRejectedValue(
    new Error('The model is taking too long to start. Try again in a minute.'),
  )
  render(page)
  const before = box()
  await userEvent.type(before, `${question}{Enter}`)
  expect(await screen.findByDisplayValue(question)).toBe(before)
  expect(screen.getAllByText(/taking too long to start/)).toHaveLength(1)
})

test('Stop while the GPU starts puts the question back and sends nothing', async () => {
  neverReady()
  render(page)
  await userEvent.type(box(), `${question}{Enter}`)
  await userEvent.click(await screen.findByRole('button', { name: 'Stop answer' }))
  expect(await screen.findByDisplayValue(question)).toBe(box())
  expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled()
  expect(api.createSession).not.toHaveBeenCalled()
})

test('leaving the page while the GPU starts ends the wait', async () => {
  neverReady()
  const { unmount } = render(page)
  await userEvent.type(box(), `${question}{Enter}`)
  await screen.findByRole('button', { name: 'Stop answer' })
  const { signal } = vi.mocked(waitForWorker).mock.lastCall![1]!
  unmount()
  expect(signal!.aborted).toBe(true)
  expect(api.createSession).not.toHaveBeenCalled()
})
