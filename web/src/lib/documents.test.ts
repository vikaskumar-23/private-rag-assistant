import type { DocumentInfo } from '../api'
import { chatBlockReason } from './documents'

const doc = (status: DocumentInfo['status']): DocumentInfo => ({
  id: status,
  filename: `${status}.pdf`,
  pages: 1,
  chunks: 1,
  status,
  kind: 'pdf',
  created_at: '',
})

test('chat waits until every document is processed', () => {
  expect(chatBlockReason([])).toMatch(/Add a PDF or an image/)
  expect(chatBlockReason([doc('ready'), doc('added')])).toMatch(/Process documents/)
  expect(chatBlockReason([doc('processing')])).toMatch(/Processing your documents/)
  expect(chatBlockReason([doc('failed')])).toMatch(/could not be read/)
  expect(chatBlockReason([doc('ready'), doc('failed')])).toBeNull()
})
