import { GpuLimitError, waitForWorker } from './worker'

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
  const failed = waitForWorker(() => {}, { intervalMs: 1 })
  await expect(failed).rejects.toThrow('Used up today.')
  await expect(failed).rejects.toBeInstanceOf(GpuLimitError)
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
