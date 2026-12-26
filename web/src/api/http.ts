import { ApiError, type ApiClient } from './client'
import { parseSSE } from './sse'
import type { ChatEvent, SendMessageInput } from './types'

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail)) {
      return body.detail.map((d: { msg?: string }) => d.msg ?? '').join('; ')
    }
  } catch {
    // Not JSON: fall through to the status text.
  }
  return `${response.status} ${response.statusText}`.trim()
}

export interface HttpOptions {
  /** Extra headers on every request (the hosted copy: visitor id and access token). */
  headers?: () => Record<string, string>
  /** Called once on a 401; returns true when a fresh token was obtained, so the call is retried. */
  onUnauthorized?: () => Promise<boolean>
}

export function createHttpClient(baseUrl: string, options: HttpOptions = {}): ApiClient {
  const extra = () => options.headers?.() ?? {}
  const url = (path: string) => `${baseUrl.replace(/\/$/, '')}${path}`

  // Required by the API on state-changing requests; it forces a CORS preflight, so other
  // websites cannot post to the local API.
  const APP_HEADER = { 'X-PrivateRAG': '1' }

  /** Every call goes through here, so an expired token is replaced for all of them. */
  async function send(target: string, init?: RequestInit): Promise<Response> {
    const unsafe = init?.method && init.method !== 'GET'
    const once = () =>
      fetch(target, {
        ...init,
        headers: { ...init?.headers, ...extra(), ...(unsafe ? APP_HEADER : {}) },
      })
    const response = await once()
    return response.status === 401 && (await options.onUnauthorized?.()) ? once() : response
  }

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response
    try {
      response = await send(url(path), init)
    } catch {
      throw new ApiError(0, `Cannot reach the PrivateRAG API at ${baseUrl || 'this site'}.`)
    }
    if (!response.ok) throw new ApiError(response.status, await errorMessage(response))
    return (response.status === 204 ? undefined : await response.json()) as T
  }

  const json = (method: string, body: unknown): RequestInit => ({
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

  return {
    health: () => request('/health'),
    listModels: () => request('/api/models'),
    listSessions: () => request('/api/sessions'),
    createSession: () => request('/api/sessions', json('POST', {})),
    deleteSession: (id) => request(`/api/sessions/${id}`, { method: 'DELETE' }),
    listMessages: (id) => request(`/api/sessions/${id}/messages`),
    getScope: async (id) =>
      (await request<{ document_ids: string[] }>(`/api/sessions/${id}/scope`)).document_ids,
    setScope: async (id, documentIds) =>
      (
        await request<{ document_ids: string[] }>(
          `/api/sessions/${id}/scope`,
          json('PUT', { document_ids: documentIds }),
        )
      ).document_ids,

    async *sendMessage(input: SendMessageInput, signal?: AbortSignal): AsyncIterable<ChatEvent> {
      const form = new FormData()
      form.set('session_id', input.sessionId)
      form.set('content', input.content)
      form.set('kind', input.kind)
      if (input.model) form.set('model', input.model)
      if (input.image) form.set('image', input.image)
      let response: Response
      try {
        response = await send(url('/api/chat'), { method: 'POST', body: form, signal })
      } catch {
        if (signal?.aborted) return
        throw new ApiError(0, `Cannot reach the PrivateRAG API at ${baseUrl}. Is it running?`)
      }
      if (!response.ok || !response.body) {
        throw new ApiError(response.status, await errorMessage(response))
      }
      for await (const raw of parseSSE(response.body)) {
        yield { event: raw.event, data: JSON.parse(raw.data) } as ChatEvent
      }
    },

    transcribe: (audio, filename) => {
      const form = new FormData()
      form.set('audio', audio, filename)
      return request('/api/transcribe', { method: 'POST', body: form })
    },
    listDocuments: () => request('/api/documents'),
    uploadDocuments: (files) => {
      const form = new FormData()
      for (const file of files) form.append('files', file)
      return request('/api/documents', { method: 'POST', body: form })
    },
    deleteDocument: (id) => request(`/api/documents/${id}`, { method: 'DELETE' }),
    processDocuments: () => request('/api/documents/process', { method: 'POST' }),
    processProgress: () => request('/api/documents/process'),
    documentFileUrl: (id) => url(`/api/documents/${id}/file`),
    getPage: (id, page) => request(`/api/documents/${id}/pages/${page}`),
    attachmentUrl: (path) => url(`/api/attachments/${path.split('/').pop()}`),
    imageSrc: async (src) => {
      if (!options.headers) return src
      const response = await send(src)
      if (!response.ok) throw new ApiError(response.status, await errorMessage(response))
      return URL.createObjectURL(await response.blob())
    },
    getResults: () => request('/api/results'),
  }
}
