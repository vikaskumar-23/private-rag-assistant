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
