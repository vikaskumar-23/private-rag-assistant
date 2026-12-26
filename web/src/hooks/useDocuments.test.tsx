import { act, render, screen } from '@testing-library/react'
import { api } from '../api'
import { DocumentsProvider, useDocuments } from './useDocuments'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function Status() {
  const { documents } = useDocuments()
  return <p>{documents[0]?.status ?? 'none'}</p>
}

test('replies slower than a second still arrive, one read at a time', async () => {
  vi.useFakeTimers()
  let reads = 0
  let open = 0
  let mostOpen = 0
  const slow = <T,>(value: () => T) => new Promise<T>((r) => setTimeout(() => r(value()), 1200))
  vi.spyOn(api, 'listDocuments').mockImplementation(async () => {
    const status = ++reads < 3 ? 'processing' : 'ready'
    mostOpen = Math.max(mostOpen, ++open)
    const doc = { id: 'd', filename: 'a.pdf', kind: 'pdf', pages: 1, chunks: 1, status }
    const list = await slow(() => [doc])
    open--
    return list as Awaited<ReturnType<typeof api.listDocuments>>
  })
  vi.spyOn(api, 'processProgress').mockImplementation(() =>
    slow(() => ({ running: false }) as Awaited<ReturnType<typeof api.processProgress>>),
  )
  render(
    <DocumentsProvider>
      <Status />
    </DocumentsProvider>,
  )
  // In small steps: React runs effects only when an act() ends.
  for (let i = 0; i < 100; i++) await act(() => vi.advanceTimersByTimeAsync(100))
  expect(screen.getByText('ready')).toBeInTheDocument()
  expect(mostOpen).toBe(1)
  expect(reads).toBe(3) // and it stops once nothing is being processed
})
