import { createShowcaseClient, type ShowcaseFixtures } from './showcase'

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
        kind: 'text',
        content: 'How long must passwords be?',
        attachment_path: null,
        citations: null,
        created_at: '2026-12-23T10:00:00Z',
      },
    ],
  },
  scopes: { s1: ['d1'] },
  documents: [],
  pages: {
    'd1:25': { document_id: 'd1', filename: 'a.pdf', page: 25, pages: 129, text: 'page text' },
  },
  attachments: { 'images/x.png': '/showcase/x.png' },
}

const client = createShowcaseClient(
  async () => fixtures,
  async () => ({
    retrieval: null,
    threshold: null,
    answers: null,
    benchmark: null,
    latency: null,
    burst: null,
  }),
)

test('replays the recorded session', async () => {
  expect(await client.listSessions()).toEqual(fixtures.sessions)
  expect((await client.listMessages('s1'))[0]?.content).toBe('How long must passwords be?')
  expect(await client.getScope('s1')).toEqual(['d1'])
  expect((await client.getPage('d1', 25)).text).toBe('page text')
  expect(client.attachmentUrl('images/x.png')).toBe('/showcase/x.png')
})

test('actions that need the local backend explain that this is a demo', async () => {
  await expect(client.createSession()).rejects.toThrow(/recorded demo/)
  await expect(client.uploadDocuments([])).rejects.toThrow(/recorded demo/)
  const stream = client.sendMessage({ sessionId: 's1', content: 'hi', kind: 'text' })
  await expect(stream[Symbol.asyncIterator]().next()).rejects.toThrow(/recorded demo/)
})

test('a page missing from the recording is a clear error', async () => {
  await expect(client.getPage('d1', 2)).rejects.toThrow(/not part of the recorded demo/)
})
