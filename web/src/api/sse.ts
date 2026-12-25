export interface RawEvent {
  event: string
  data: string
}

/** Reads a Server-Sent Events stream from a fetch body (EventSource cannot POST). */
export async function* parseSSE(stream: ReadableStream<Uint8Array>): AsyncGenerator<RawEvent> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let event = 'message'
  let data: string[] = []

  const takeLine = (line: string): RawEvent | null => {
    if (line === '') {
      const complete = data.length ? { event, data: data.join('\n') } : null
      event = 'message'
      data = []
      return complete
    }
    if (line.startsWith(':')) return null
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
    return null
  }

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let newline: number
    while ((newline = buffer.search(/\r?\n/)) !== -1) {
      const line = buffer.slice(0, newline)
      buffer = buffer.slice(buffer[newline] === '\r' ? newline + 2 : newline + 1)
      const complete = takeLine(line)
      if (complete) yield complete
    }
  }
  buffer += decoder.decode()
  const last = takeLine(buffer) ?? takeLine('')
  if (last) yield last
}
