import { authHeaders, refresh } from '../api/session'

interface WaitOptions {
  intervalMs?: number
  timeoutMs?: number
  signal?: AbortSignal
}

/** The hosted copy's GPU worker sleeps when idle. Ask it to start, then poll a cheap status
 * route until it is ready, so no request is held open through a cold start (the host cuts web
 * requests after 150 s). Rejects when `signal` is aborted. */
export async function waitForWorker(
  onWaiting: (seconds: number) => void,
  // A cold start takes about 35 s; a GPU queue can add minutes.
  { intervalMs = 2000, timeoutMs = 360_000, signal }: WaitOptions = {},
): Promise<void> {
  const call = async (method: 'POST' | 'GET', path: string) => {
    const send = () =>
      fetch(path, { method, headers: { 'X-PrivateRAG': '1', ...authHeaders() }, signal })
    let response = await send()
    if (response.status === 401 && (await refresh())) response = await send()
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
      throw new Error(
        typeof body?.detail === 'string'
          ? body.detail
          : 'The model server could not be reached. Try again soon.',
      )
    }
    return (await response.json()) as { state: string; waited_s?: number; detail?: string }
  }
  let status = await call('POST', '/api/worker/start')
  const started = Date.now()
  while (status.state !== 'ready') {
    if (status.state === 'limit')
      throw new Error(
        status.detail ??
          'The GPU has been on for its daily limit. Answers return at 5:30 am India time (midnight UTC).',
      )
    // It was asked to start, so asleep means that this start failed.
    if (status.state === 'asleep')
      throw new Error('The model did not start. Try again in a minute.')
    if (Date.now() - started > timeoutMs)
      throw new Error('The model is taking too long to start. Try again in a minute.')
    onWaiting(Math.round((Date.now() - started) / 1000))
    signal?.throwIfAborted()
    await new Promise<void>((resolve, reject) => {
      const stop = () => {
        clearTimeout(timer)
        reject(signal?.reason)
      }
      const timer = setTimeout(() => {
        signal?.removeEventListener('abort', stop)
        resolve()
      }, intervalMs)
      signal?.addEventListener('abort', stop, { once: true })
    })
    status = await call('GET', '/api/worker/status')
  }
}
