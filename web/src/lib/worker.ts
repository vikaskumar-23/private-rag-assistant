/** The hosted copy's GPU worker sleeps when idle. Ask it to start, then poll a cheap status
 * route until it is ready, so no request is held open through a cold start (the host cuts web
 * requests after 150 s). */
/** Today's GPU minutes are used up (the count resets at midnight UTC). */
export class GpuLimitError extends Error {}

export async function waitForWorker(
  onWaiting: (seconds: number) => void,
  { intervalMs = 2000, timeoutMs = 360_000 } = {}, // a cold start takes about 35 s; a GPU queue can add minutes
): Promise<void> {
  const call = async (method: 'POST' | 'GET', path: string) => {
    const response = await fetch(path, { method, headers: { 'X-PrivateRAG': '1' } })
    if (!response.ok) throw new Error('The model server could not be reached. Try again soon.')
    return (await response.json()) as { state: string; waited_s?: number; detail?: string }
  }
  let status = await call('POST', '/api/worker/start')
  const started = Date.now()
  while (status.state !== 'ready') {
    if (status.state === 'limit')
      throw new GpuLimitError(
        status.detail ??
          'The GPU has been on for its daily limit. Live answers return at 5:30 am India time (midnight UTC).',
      )
    if (Date.now() - started > timeoutMs)
      throw new Error('The model is taking too long to start. Try again in a minute.')
    onWaiting(Math.round((Date.now() - started) / 1000))
    await new Promise((resolve) => setTimeout(resolve, intervalMs))
    status = await call('GET', '/api/worker/status')
  }
}
