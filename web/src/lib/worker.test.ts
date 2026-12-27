import { signIn } from '../api/session'
import { waitForWorker } from './worker'

test('starts the worker, polls the status route, and resolves once it is ready', async () => {
  const replies = [{ state: 'starting' }, { state: 'starting' }, { state: 'ready' }]
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockImplementation(async () => new Response(JSON.stringify(replies.shift())))
  const waits: number[] = []
  await waitForWorker((s) => waits.push(s), { intervalMs: 1 })
  expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
    '/api/worker/start',
    '/api/worker/status',
    '/api/worker/status',
  ])
  expect(waits.length).toBe(2)
  vi.restoreAllMocks()
})

test('stops with the server message once the daily GPU time is used up', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(
    async () => new Response(JSON.stringify({ state: 'limit', detail: 'Used up today.' })),
  )
  await expect(waitForWorker(() => {}, { intervalMs: 1 })).rejects.toThrow('Used up today.')
  vi.restoreAllMocks()
})

test('a worker that failed to start is reported at once, not after minutes of polling', async () => {
  const replies = [{ state: 'starting' }, { state: 'asleep' }]
  vi.spyOn(globalThis, 'fetch').mockImplementation(
    async () => new Response(JSON.stringify(replies.shift())),
  )
  await expect(waitForWorker(() => {}, { intervalMs: 1 })).rejects.toThrow(/did not start/)
  vi.restoreAllMocks()
})

test('stopping ends the wait at once and asks nothing more', async () => {
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockImplementation(async () => new Response('{"state":"starting"}'))
  const stop = new AbortController()
  const waiting = waitForWorker(() => stop.abort(), { intervalMs: 60_000, signal: stop.signal })
  await expect(waiting).rejects.toThrow()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  vi.restoreAllMocks()
})

test('starts it as the signed-in user, with a new token if the old one has ended', async () => {
  const user = (access_token: string) =>
    new Response(JSON.stringify({ access_token, email: 'a@b.co' }))
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(user('old'))
    .mockResolvedValueOnce(new Response('{}', { status: 401 }))
    .mockResolvedValueOnce(user('new'))
    .mockResolvedValueOnce(new Response('{"state":"ready"}'))
  await signIn('login', 'a@b.co', 'correct horse')
  await waitForWorker(() => {})
  const sent = fetchMock.mock.calls.map(([path, init]) => [
    path,
    (init!.headers as Record<string, string>).Authorization,
  ])
  expect(sent.slice(1)).toEqual([
    ['/api/worker/start', 'Bearer old'],
    ['/api/auth/refresh', undefined],
    ['/api/worker/start', 'Bearer new'],
  ])
  vi.restoreAllMocks()
})

test('a refused start shows the reason the server gave', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(
    new Response('{"detail":"You have asked 10 questions today."}', { status: 429 }),
  )
  await expect(waitForWorker(() => {})).rejects.toThrow('You have asked 10 questions today.')
  vi.restoreAllMocks()
})
