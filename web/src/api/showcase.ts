import { repoUrl } from '../config'
import { isRefusal } from '../lib/refusal'
import { ApiError, type ApiClient } from './client'
import type {
  ChatEvent,
  Citation,
  DocumentInfo,
  Message,
  ModelInfo,
  PageText,
  ProcessProgress,
  Results,
  Session,
} from './types'

/** A real local session captured by scripts/record_showcase.py. */
export interface ShowcaseFixtures {
  recorded_at: string
  models: ModelInfo[]
  sessions: Session[]
  messages: Record<string, Message[]>
  scopes: Record<string, string[]>
  documents: DocumentInfo[]
  pages: Record<string, PageText>
  attachments: Record<string, string>
}

export interface RecordedQuestion {
  content: string
  kind: Message['kind']
  attachmentPath: string | null
}

interface Recording extends RecordedQuestion {
  answer: string
  citations: Citation[]
}

export const DEMO_ONLY = `This is a recorded demo, so it cannot do that.${
  repoUrl ? ' Clone the repository to run PrivateRAG on your machine.' : ''
}`

const demoOnly = (): never => {
  throw new ApiError(403, DEMO_ONLY)
}

function recordings(f: ShowcaseFixtures): Recording[] {
  const found: Recording[] = []
  for (const session of [...f.sessions].reverse()) {
    const list = f.messages[session.id] ?? []
    list.forEach((m, i) => {
      const reply = list[i + 1]
      if (m.role !== 'user' || reply?.role !== 'assistant') return
      found.push({
        content: m.content,
        kind: m.kind,
        attachmentPath: m.attachment_path,
        answer: reply.content,
        citations: reply.citations ?? [],
      })
    })
  }
  return found
}

/** The recorded questions, offered as suggested messages in the demo. */
export function recordedQuestions(f: ShowcaseFixtures): RecordedQuestion[] {
  return recordings(f).map(({ content, kind, attachmentPath }) => ({
    content,
    kind,
    attachmentPath,
  }))
}

/** The recorded answer to one of the sample questions, or null if it was not recorded. */
export function recordedAnswer(
  f: ShowcaseFixtures,
  content: string,
): { answer: string; citations: Citation[] } | null {
  const found = recordings(f).find((r) => r.content === content)
  return found ? { answer: found.answer, citations: found.citations } : null
}

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** Replays real recorded answers. The sample documents start as added; "Process documents"
 * replays the indexing steps with the recorded page and passage counts. `stepMs` paces it. */
export function createShowcaseClient(
  loadFixtures: () => Promise<ShowcaseFixtures>,
  loadResults: () => Promise<Results>,
  stepMs = 600,
): ApiClient {
  let cached: Promise<ShowcaseFixtures> | null = null
  const fixtures = () => (cached ??= loadFixtures())
  let attachments: Record<string, string> = {}
  void fixtures().then((f) => (attachments = f.attachments))

  let processed = false
  let progress: ProcessProgress = {
    running: false,
    step: 'idle',
    current: null,
    done: 0,
    total: 0,
    pages: 0,
    chunks: 0,
    failed: 0,
  }
  const sessions: Session[] = []
  const messages: Record<string, Message[]> = {}
  let nextId = 1

  async function replayProcessing() {
    const docs = (await fixtures()).documents
    progress = { ...progress, running: true, total: docs.length, done: 0, pages: 0, chunks: 0 }
    for (const doc of docs) {
      progress.current = doc.filename
      for (const step of ['read', 'split', 'embed'] as const) {
        progress.step = step
        await pause(stepMs)
      }
      progress.done += 1
      progress.pages += doc.pages ?? 0
      progress.chunks += doc.chunks
    }
    processed = true
    progress = { ...progress, running: false, step: 'ready', current: null }
  }

  return {
    health: async () => ({ status: 'ok', ollama: false }),
    listModels: async () => (await fixtures()).models,
    listSessions: async () => [...sessions].reverse(),
    createSession: async () => {
      const session = {
        id: `demo-${sessions.length + 1}`,
        title: 'Demo chat',
        created_at: new Date().toISOString(),
      }
      sessions.push(session)
      messages[session.id] = []
      return session
    },
    deleteSession: async () => demoOnly(),
    listMessages: async (id) => [...(messages[id] ?? [])],
    getScope: async () => [],
    setScope: async (_id, ids) => ids,
    async *sendMessage(input): AsyncIterable<ChatEvent> {
      const recorded = recordings(await fixtures()).find((r) => r.content === input.content)
      if (!recorded) demoOnly()
      const found = recorded as Recording
      const list = (messages[input.sessionId] ??= [])
      const session = sessions.find((s) => s.id === input.sessionId)
      if (session && list.length === 0) session.title = found.content // as the app names chats
      const now = new Date().toISOString()
      const question: Message = {
        id: nextId++,
        session_id: input.sessionId,
        role: 'user',
        kind: found.kind,
        content: found.content,
        attachment_path: found.attachmentPath,
        citations: null,
        created_at: now,
      }
      list.push(question)
      yield { event: 'meta', data: { user_message_id: question.id, model: input.model ?? '' } }
      for (const word of found.answer.match(/\S+\s*/g) ?? []) {
        await pause(stepMs / 30)
        yield { event: 'token', data: { t: word } }
      }
      const answer: Message = {
        ...question,
        id: nextId++,
        role: 'assistant',
        kind: 'text',
        content: found.answer,
        attachment_path: null,
        citations: found.citations,
      }
      list.push(answer)
      yield {
        event: 'done',
        data: {
          message_id: answer.id,
          citations: found.citations,
          refused: isRefusal(found.answer),
          mode: found.attachmentPath ? 'vision' : 'rag',
        },
      }
    },
    transcribe: async () => demoOnly(),
    listDocuments: async (): Promise<DocumentInfo[]> =>
      (await fixtures()).documents.map((d) =>
        processed
          ? { ...d, kind: d.kind ?? 'pdf' }
          : {
              ...d,
              kind: d.kind ?? 'pdf',
              status: progress.running ? 'processing' : 'added',
              chunks: 0,
              pages: null,
            },
      ),
    uploadDocuments: async () => demoOnly(),
    deleteDocument: async () => demoOnly(),
    processDocuments: async () => {
      if (!progress.running && !processed) void replayProcessing()
      progress = { ...progress, running: !processed, step: processed ? 'ready' : 'read' }
      return progress
    },
    processProgress: async () => ({ ...progress }),
    documentFileUrl: () => '',
    getPage: async (id, page) => {
      const found = (await fixtures()).pages[`${id}:${page}`]
      if (!found) throw new ApiError(404, `Page ${page} is not part of the recorded demo.`)
      return found
    },
    attachmentUrl: (path) => attachments[path] ?? '',
    imageSrc: async (src) => src,
    getResults: loadResults,
  }
}

const reportFiles = import.meta.glob<unknown>('../../../api/reports/*.json', { import: 'default' })

/** The committed evaluation reports, bundled at build time. */
export async function loadBundledResults(): Promise<Results> {
  const results: Results = {
    retrieval: null,
    threshold: null,
    answers: null,
    benchmark: null,
    latency: null,
    burst: null,
    extra_comparisons: null,
    images: null,
    extra_reworded: null,
  }
  for (const [path, load] of Object.entries(reportFiles)) {
    const name = path.split('/').pop()!.replace('.json', '') as keyof Results
    if (name in results) Object.assign(results, { [name]: await load() })
  }
  return results
}
