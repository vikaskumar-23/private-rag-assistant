import { parseSSE } from './sse'

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
}

async function collect(stream: ReadableStream<Uint8Array>) {
  const events = []
  for await (const event of parseSSE(stream)) events.push(event)
  return events
}

test('parses events split across chunks', async () => {
  const events = await collect(
    streamOf('event: tok', 'en\ndata: {"t":"Hel"}\n', '\nevent: token\ndata: {"t":"lo"}\n\n'),
  )
  expect(events).toEqual([
    { event: 'token', data: '{"t":"Hel"}' },
    { event: 'token', data: '{"t":"lo"}' },
  ])
})

test('joins multi-line data and handles CRLF', async () => {
  const events = await collect(streamOf('event: done\r\ndata: line1\r\ndata: line2\r\n\r\n'))
  expect(events).toEqual([{ event: 'done', data: 'line1\nline2' }])
})

test('decodes multi-byte characters split between chunks', async () => {
  const bytes = new TextEncoder().encode('event: token\ndata: {"t":"€"}\n\n')
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(bytes.slice(0, 22))
      controller.enqueue(bytes.slice(22))
      controller.close()
    },
  })
  expect(await collect(stream)).toEqual([{ event: 'token', data: '{"t":"€"}' }])
})

test('defaults the event name to message and ignores comments', async () => {
  const events = await collect(streamOf(': keep-alive\n\ndata: hi\n\n'))
  expect(events).toEqual([{ event: 'message', data: 'hi' }])
})
