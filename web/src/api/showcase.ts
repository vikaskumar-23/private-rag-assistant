import { repoUrl } from '../config'
import { ApiError, type ApiClient } from './client'
import type {
  ChatEvent,
  DocumentInfo,
  Message,
  ModelInfo,
  PageText,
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

export const DEMO_ONLY = `This is a recorded demo, so it cannot do that.${
  repoUrl ? ' Clone the repository to run PrivateRAG on your machine.' : ''
}`

const demoOnly = (): never => {
  throw new ApiError(403, DEMO_ONLY)
}

export function createShowcaseClient(
  loadFixtures: () => Promise<ShowcaseFixtures>,
  loadResults: () => Promise<Results>,
): ApiClient {
  let cached: Promise<ShowcaseFixtures> | null = null
  const fixtures = () => (cached ??= loadFixtures())
  let attachments: Record<string, string> = {}
  void fixtures().then((f) => (attachments = f.attachments))

  return {
    health: async () => ({ status: 'ok', ollama: false }),
    listModels: async () => (await fixtures()).models,
    listSessions: async () => (await fixtures()).sessions,
    createSession: async () => demoOnly(),
    deleteSession: async () => demoOnly(),
    listMessages: async (id) => (await fixtures()).messages[id] ?? [],
    getScope: async (id) => (await fixtures()).scopes[id] ?? [],
    setScope: async () => demoOnly(),
    // eslint-disable-next-line require-yield
    async *sendMessage(): AsyncIterable<ChatEvent> {
      demoOnly()
    },
    transcribe: async () => demoOnly(),
    listDocuments: async (): Promise<DocumentInfo[]> => (await fixtures()).documents,
    uploadDocuments: async () => demoOnly(),
    deleteDocument: async () => demoOnly(),
    getPage: async (id, page) => {
      const found = (await fixtures()).pages[`${id}:${page}`]
      if (!found) throw new ApiError(404, `Page ${page} is not part of the recorded demo.`)
      return found
    },
    attachmentUrl: (path) => attachments[path] ?? '',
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
  }
  for (const [path, load] of Object.entries(reportFiles)) {
    const name = path.split('/').pop()!.replace('.json', '') as keyof Results
    if (name in results) Object.assign(results, { [name]: await load() })
  }
  return results
}
