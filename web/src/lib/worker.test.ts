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
