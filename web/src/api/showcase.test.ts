import {
  createShowcaseClient,
  recordedAnswer,
  recordedQuestions,
  type ShowcaseFixtures,
} from './showcase'
import type { ChatEvent } from './types'

const fixtures: ShowcaseFixtures = {
  recorded_at: '2026-12-23T10:00:00Z',
  models: [],
  sessions: [{ id: 's1', title: 'Password rules', created_at: '2026-12-23T10:00:00Z' }],
  messages: {
    s1: [
      {
        id: 1,
        session_id: 's1',
        role: 'user',
        kind: 'voice',
        content: 'How long must passwords be?',
        attachment_path: null,
        citations: null,
        created_at: '2026-12-23T10:00:00Z',
      },
      {
        id: 2,
        session_id: 's1',
        role: 'assistant',
        kind: 'text',
        content: 'At least 15 characters [1].',
        attachment_path: null,
        citations: [
          { n: 1, document_id: 'd1', filename: 'a.pdf', page: 25, chunk_id: 'd1:25:0', text: 'x' },
        ],
        created_at: '2026-12-23T10:00:01Z',
      },
    ],
  },
  scopes: { s1: ['d1'] },
  documents: [
    {
      id: 'd1',
      filename: 'a.pdf',
      pages: 129,
      chunks: 914,
      status: 'ready',
      kind: 'pdf',
      created_at: '2026-12-23T09:00:00Z',
    },
  ],
  pages: {
    'd1:25': { document_id: 'd1', filename: 'a.pdf', page: 25, pages: 129, text: 'page text' },
  },
  attachments: { 'images/x.png': '/showcase/x.png' },
}

const noResults = async () => ({
  retrieval: null,
  threshold: null,
  answers: null,
  benchmark: null,
  latency: null,
  burst: null,
})

const make = () => createShowcaseClient(async () => fixtures, noResults, 0)

async function collect(stream: AsyncIterable<ChatEvent>) {
  const events: ChatEvent[] = []
  for await (const e of stream) events.push(e)
  return events
}

test('sample documents start added, and processing replays to ready', async () => {
  const client = make()
  expect((await client.listDocuments())[0]).toMatchObject({ status: 'added', chunks: 0 })
  await client.processDocuments()
  await vi.waitFor(async () => expect((await client.processProgress()).running).toBe(false))
  const progress = await client.processProgress()
  expect(progress).toMatchObject({ done: 1, total: 1, pages: 129, chunks: 914, step: 'ready' })
  expect((await client.listDocuments())[0]).toMatchObject({ status: 'ready', chunks: 914 })
})

test('a recorded question streams its recorded answer and is kept in the chat', async () => {
  const client = make()
  const session = await client.createSession()
  const events = await collect(
    client.sendMessage({
      sessionId: session.id,
      content: 'How long must passwords be?',
      kind: 'voice',
    }),
  )
  const text = events.flatMap((e) => (e.event === 'token' ? [e.data.t] : [])).join('')
  expect(text).toBe('At least 15 characters [1].')
  const done = events.at(-1)
  expect(done?.event === 'done' && done.data.citations[0]?.page).toBe(25)
  const saved = await client.listMessages(session.id)
  expect(saved.map((m) => [m.role, m.kind])).toEqual([
    ['user', 'voice'],
    ['assistant', 'text'],
  ])
})

test('questions that were not recorded explain that this is a demo', async () => {
  const client = make()
  const stream = client.sendMessage({ sessionId: 'x', content: 'hi', kind: 'text' })
  await expect(stream[Symbol.asyncIterator]().next()).rejects.toThrow(/recorded demo/)
  await expect(client.uploadDocuments([])).rejects.toThrow(/recorded demo/)
})

test('recorded questions are offered as suggestions', () => {
  expect(recordedQuestions(fixtures)).toEqual([
    { content: 'How long must passwords be?', kind: 'voice', attachmentPath: null },
  ])
})

test('a page missing from the recording is a clear error', async () => {
  await expect(make().getPage('d1', 2)).rejects.toThrow(/not part of the recorded demo/)
})

test('the recorded answer to a sample question can be looked up by its text', () => {
  expect(recordedAnswer(fixtures, 'How long must passwords be?')).toEqual({
    answer: 'At least 15 characters [1].',
    citations: fixtures.messages.s1?.[1]?.citations,
  })
  expect(recordedAnswer(fixtures, 'Something else')).toBeNull()
})

test('a question asked later does not appear in a list that was read before', async () => {
  const client = make()
  const { id } = await client.createSession()
  const before = await client.listMessages(id)
  const input = { sessionId: id, content: 'How long must passwords be?', kind: 'text' as const }
  for await (const event of client.sendMessage(input)) expect(event).toBeDefined()
  expect(before).toHaveLength(0)
  expect(await client.listMessages(id)).toHaveLength(2)
})
