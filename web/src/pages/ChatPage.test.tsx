import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { api, type Message } from '../api'
import { waitForWorker } from '../lib/worker'
import { ChatRoute } from './ChatPage'

vi.mock('../api', () => ({
  isHosted: true,
  isShowcase: false,
  api: {
    listModels: async () => [],
    createSession: vi.fn(),
    listMessages: vi.fn(),
    sendMessage: vi.fn(),
    attachmentUrl: () => '',
  },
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

vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    disconnect() {}
  },
)

const pageAt = (path: string) => (
  <MemoryRouter initialEntries={[path]}>
    <Routes>
      <Route path="/" element={<ChatRoute />} />
      <Route path="/chat/:sessionId" element={<ChatRoute />} />
    </Routes>
  </MemoryRouter>
)
const page = pageAt('/')
const question = 'What is the minimum password length?'
const sample = 'What is the minimum password length for single-factor authentication?'
const conversation = () => within(screen.getByRole('region', { name: 'Conversation' }))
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

test('a first question is in the conversation at once, before the GPU is ready', async () => {
  neverReady()
  render(page)
  await userEvent.type(box(), `${question}{Enter}`)
  expect(conversation().getByText(question)).toBeInTheDocument()
  expect(conversation().getByRole('status')).toHaveTextContent(/starting the model/i)
  await userEvent.click(screen.getByRole('button', { name: 'Stop answer' }))
  expect(conversation().queryByText(question)).not.toBeInTheDocument()
})

test('a later question is in the conversation at once too', async () => {
  neverReady()
  const earlier = { id: 1, role: 'user', kind: 'text', content: 'Earlier question' } as Message
  vi.mocked(api.listMessages).mockResolvedValue([earlier])
  render(pageAt('/chat/s1'))
  await conversation().findByText('Earlier question')
  await userEvent.type(box(), `${question}{Enter}`)
  expect(conversation().getByText(question)).toBeInTheDocument()
})

test('the first question stays in view on the page of the new chat', async () => {
  vi.mocked(waitForWorker).mockResolvedValue()
  vi.mocked(api.createSession).mockResolvedValueOnce({ id: 's2', title: '', created_at: '' })
  vi.mocked(api.listMessages).mockReturnValue(new Promise(() => {}))
  vi.mocked(api.sendMessage).mockImplementation(async function* () {
    await new Promise(() => {})
    yield { event: 'token', data: { t: '' } }
  })
  render(page)
  await userEvent.type(box(), `${question}{Enter}`)
  await waitFor(() => expect(api.sendMessage).toHaveBeenCalled())
  expect(conversation().getByText(question)).toBeInTheDocument()
  expect(screen.queryByText(/loading the conversation/i)).not.toBeInTheDocument()
})

test('sample questions scroll with the conversation and give way to the recorded answer', async () => {
  neverReady()
  render(page)
  await userEvent.click(await conversation().findByRole('button', { name: sample }))
  expect(screen.queryByText('Sample questions')).not.toBeInTheDocument()
  expect(conversation().getByRole('region', { name: 'Recorded answer' })).toBeInTheDocument()
  expect(conversation().getAllByText(sample)).toHaveLength(1)
})

test('if a sample question cannot be sent, the reason is shown under it', async () => {
  vi.mocked(waitForWorker).mockResolvedValue()
  vi.mocked(api.createSession).mockRejectedValueOnce(new Error('Too many chats.'))
  render(page)
  await userEvent.click(await screen.findByRole('button', { name: sample }))
  expect(await conversation().findByText('Too many chats.')).toBeInTheDocument()
  expect(conversation().getByRole('region', { name: 'Recorded answer' })).toBeInTheDocument()
  expect(conversation().getByText('Sample questions')).toBeInTheDocument()
})
