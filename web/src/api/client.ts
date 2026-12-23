import type {
  ChatEvent,
  DocumentInfo,
  Health,
  Message,
  ModelInfo,
  PageText,
  Results,
  SendMessageInput,
  Session,
  Transcript,
} from './types'

/** Everything the UI needs from the backend. Implemented over HTTP, or by the recorded demo. */
export interface ApiClient {
  health(): Promise<Health>
  listModels(): Promise<ModelInfo[]>
  listSessions(): Promise<Session[]>
  createSession(): Promise<Session>
  deleteSession(id: string): Promise<void>
  listMessages(sessionId: string): Promise<Message[]>
  getScope(sessionId: string): Promise<string[]>
  setScope(sessionId: string, documentIds: string[]): Promise<string[]>
  sendMessage(input: SendMessageInput, signal?: AbortSignal): AsyncIterable<ChatEvent>
  transcribe(audio: Blob, filename: string): Promise<Transcript>
  listDocuments(): Promise<DocumentInfo[]>
  uploadDocuments(files: File[]): Promise<DocumentInfo[]>
  deleteDocument(id: string): Promise<void>
  getPage(documentId: string, page: number): Promise<PageText>
  attachmentUrl(attachmentPath: string): string
  getResults(): Promise<Results>
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
