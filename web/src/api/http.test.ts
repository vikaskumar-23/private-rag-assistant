import type { ChatEvent } from './types'
import { createHttpClient } from './http'

const unauthorized = () => new Response('{"detail":"Please sign in again"}', { status: 401 })
const stream = () => new Response('event: token\ndata: {"t":"Hi"}\n\n', { status: 200 })

let token: string
const client = (refreshed: boolean) => {
  token = 'old'
  return createHttpClient('', {
    headers: () => ({ Authorization: `Bearer ${token}` }),
    onUnauthorized: async () => {
      token = 'new'
      return refreshed
    },
  })
}
const sentTokens = (mock: { mock: { calls: unknown[][] } }) =>
  mock.mock.calls.map((c) => new Headers((c[1] as RequestInit).headers).get('Authorization'))

afterEach(() => vi.restoreAllMocks())

test('a question asked with an expired token is sent again with a fresh one', async () => {
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(unauthorized())
    .mockResolvedValueOnce(stream())
  const events: ChatEvent[] = []
  const answer = client(true).sendMessage({ sessionId: 's', content: 'Hello?', kind: 'text' })
  for await (const event of answer) events.push(event)
  expect(events).toEqual([{ event: 'token', data: { t: 'Hi' } }])
  expect(sentTokens(fetchMock)).toEqual(['Bearer old', 'Bearer new'])
  const resent = fetchMock.mock.calls[1]![1]!
  expect((resent.body as FormData).get('content')).toBe('Hello?')
  expect(new Headers(resent.headers).get('X-PrivateRAG')).toBe('1')
})

test('a chat image is read again with a fresh token', async () => {
  URL.createObjectURL = () => 'blob:picture'
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(unauthorized())
    .mockResolvedValueOnce(new Response('png'))
  expect(await client(true).imageSrc('/api/attachments/a.png')).toBe('blob:picture')
  expect(sentTokens(fetchMock)).toEqual(['Bearer old', 'Bearer new'])
})

test('without a fresh token the question fails once with the reason', async () => {
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(unauthorized())
  const answer = client(false).sendMessage({ sessionId: 's', content: 'Hello?', kind: 'text' })
  await expect(answer[Symbol.asyncIterator]().next()).rejects.toThrow('Please sign in again')
  expect(fetchMock).toHaveBeenCalledTimes(1)
})
