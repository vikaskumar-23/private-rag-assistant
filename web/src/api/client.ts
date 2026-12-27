import type {
  ChatEvent,
  DocumentInfo,
  Health,
  Message,
  ModelInfo,
  PageText,
  ProcessProgress,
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
  sendMessage(input: SendMessageInput, signal?: AbortSignal): AsyncIterable<ChatEvent>
  /** Ends the answer being written in this chat; resolves once what it has so far is stored. */
  stopAnswer(sessionId: string): Promise<void>
  transcribe(audio: Blob, filename: string): Promise<Transcript>
  listDocuments(): Promise<DocumentInfo[]>
  uploadDocuments(files: File[]): Promise<DocumentInfo[]>
  deleteDocument(id: string): Promise<void>
  processDocuments(): Promise<ProcessProgress>
  processProgress(): Promise<ProcessProgress>
  documentFileUrl(id: string): string
  getPage(documentId: string, page: number): Promise<PageText>
  attachmentUrl(attachmentPath: string): string
  /** A src for <img>: the URL itself locally, a blob URL fetched with the sign-in headers when hosted. */
  imageSrc(url: string): Promise<string>
  getResults(): Promise<Results>
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
