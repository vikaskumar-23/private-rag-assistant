import type { DocumentInfo } from '../api'

/** Why the chat cannot answer from the documents yet, or null when it can. */
export function chatBlockReason(documents: DocumentInfo[]): string | null {
  if (documents.length === 0)
    return 'Add a PDF or an image in the documents panel, then click Process documents.'
  if (documents.some((d) => d.status === 'processing'))
    return 'Processing your documents. You can ask when they show Ready.'
  if (documents.some((d) => d.status === 'added'))
    return 'Some documents are not processed yet. Click Process documents first.'
  if (!documents.some((d) => d.status === 'ready'))
    return 'Your documents could not be read. Remove them or add others.'
  return null
}
