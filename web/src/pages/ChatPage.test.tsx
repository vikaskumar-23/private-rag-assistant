import { act, render, screen, waitFor, within } from '@testing-library/react'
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
    stopAnswer: vi.fn(async () => {}),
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

test('a refused question stays on the page with the reason', async () => {
  vi.mocked(waitForWorker).mockResolvedValue()
  vi.mocked(api.createSession).mockResolvedValueOnce({ id: 's3', title: '', created_at: '' })
  vi.mocked(api.listMessages).mockResolvedValue([])
  // eslint-disable-next-line require-yield
  vi.mocked(api.sendMessage).mockImplementation(async function* () {
    throw new Error('You have asked 10 questions today. Try tomorrow.')
  })
  render(page)
  await userEvent.type(box(), `${question}{Enter}`)
  expect(await conversation().findByRole('alert')).toHaveTextContent(/10 questions today/)
  expect(conversation().getByText(question)).toBeInTheDocument()
  expect(conversation().queryByRole('status')).not.toBeInTheDocument()
  expect(box()).toBeEnabled()
})

test('Stop tells the server, then closes the stream and shows what was stored', async () => {
  const stored = [
    { id: 1, role: 'user', kind: 'text', content: question },
    { id: 2, role: 'assistant', kind: 'text', content: 'At least' },
  ] as Message[]
  vi.mocked(waitForWorker).mockResolvedValue()
  vi.mocked(api.listMessages).mockResolvedValue([])
  let signal: AbortSignal | undefined
  vi.mocked(api.sendMessage).mockImplementation(async function* (_input, s) {
    signal = s
    yield { event: 'token', data: { t: 'At least fif' } }
    await new Promise((resolve) => s!.addEventListener('abort', resolve))
  })
  vi.mocked(api.stopAnswer).mockImplementation(async () => {
    expect(signal!.aborted).toBe(false) // closed first, the answer so far might not be stored yet
    vi.mocked(api.listMessages).mockResolvedValue(stored)
  })
  render(pageAt('/chat/s4'))
  await userEvent.type(box(), `${question}{Enter}`)
  await conversation().findByText('At least fif')
  await userEvent.click(screen.getByRole('button', { name: 'Stop answer' }))
  expect(await conversation().findByText('At least')).toBeInTheDocument()
  expect(api.stopAnswer).toHaveBeenCalledWith('s4')
  expect(signal!.aborted).toBe(true)
  expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument()
})

test('a follow-up keeps its text and Stop when the last stream ends late', async () => {
  vi.mocked(waitForWorker).mockResolvedValue()
  vi.mocked(api.listMessages).mockResolvedValue([])
  let endFirst = () => {}
  vi.mocked(api.sendMessage)
    .mockImplementationOnce(async function* () {
      yield {
        event: 'done',
        data: { message_id: 2, citations: [], refused: false, mode: 'chat' },
      }
      await new Promise<void>((resolve) => (endFirst = resolve)) // the server is still saving
    })
    .mockImplementationOnce(async function* () {
      yield { event: 'token', data: { t: 'Second answer' } }
      await new Promise(() => {})
    })
  render(pageAt('/chat/s5'))
  await userEvent.type(box(), 'First?{Enter}')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument())
  await userEvent.type(box(), 'Second?{Enter}')
  await conversation().findByText('Second answer')
  await act(async () => endFirst())
  expect(conversation().getByText('Second answer')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Stop answer' })).toBeInTheDocument()
})

test('the hosted copy offers no ready-made questions, only what the samples are about', async () => {
  render(page)
  expect(await conversation().findByText(/try the samples: postgresql/i)).toBeInTheDocument()
  expect(conversation().queryByRole('button')).not.toBeInTheDocument()
})
