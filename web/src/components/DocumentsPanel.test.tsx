import { fireEvent, render, screen } from '@testing-library/react'
import type { DocumentInfo, ProcessProgress } from '../api'
import { DocumentsPanel } from './DocumentsPanel'

const added: DocumentInfo = {
  id: 'd1',
  filename: 'policy.pdf',
  pages: null,
  chunks: 0,
  status: 'added',
  kind: 'pdf',
  created_at: '',
}

const finished: ProcessProgress = {
  running: false,
  step: 'ready',
  current: null,
  done: 1,
  total: 1,
  pages: 36,
  chunks: 595,
  failed: 0,
}

const noop = async () => undefined

test('added documents can be processed with one button', () => {
  const process = vi.fn(noop)
  render(
    <DocumentsPanel
      documents={[added]}
      progress={null}
      onProcess={process}
      onUpload={noop}
      onRemove={noop}
    />,
  )
  expect(screen.getByText(/not processed yet/i)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Process documents' }))
  expect(process).toHaveBeenCalled()
})

test('the steps of the last run are shown with their counts', () => {
  render(
    <DocumentsPanel
      documents={[{ ...added, status: 'ready', chunks: 595, pages: 36 }]}
      progress={finished}
      onProcess={noop}
      onUpload={noop}
      onRemove={noop}
    />,
  )
  expect(screen.getByText('36 pages')).toBeInTheDocument()
  expect(screen.getAllByText('595 passages').length).toBeGreaterThan(0)
  expect(screen.queryByRole('button', { name: 'Process documents' })).not.toBeInTheDocument()
})

test('the samples can be processed but not added to or removed', () => {
  render(
    <DocumentsPanel
      documents={[added]}
      progress={null}
      onProcess={noop}
      onUpload={noop}
      onRemove={noop}
      samplesOnly
    />,
  )
  expect(screen.getByRole('heading', { name: 'Sample documents' })).toBeInTheDocument()
  expect(screen.getAllByRole('button')).toEqual([
    screen.getByRole('button', { name: 'Process documents' }),
  ])
})

test('a document left processing by a stopped server can be processed again', () => {
  const process = vi.fn(noop)
  render(
    <DocumentsPanel
      documents={[{ ...added, status: 'processing' }]}
      progress={finished}
      onProcess={process}
      onUpload={noop}
      onRemove={noop}
    />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Process documents' }))
  expect(process).toHaveBeenCalled()
})

test('a failed document says why', () => {
  render(
    <DocumentsPanel
      documents={[{ ...added, status: 'failed' }]}
      progress={{ ...finished, failed: 1, error: 'more than 300 pages' }}
      onProcess={noop}
      onUpload={noop}
      onRemove={noop}
    />,
  )
  expect(screen.getByText('1 could not be read: more than 300 pages.')).toBeInTheDocument()
})
