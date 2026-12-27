// Same rule as is_refusal() in api/app/rag/prompt.py.
export const NOT_FOUND = "I couldn't find this in your documents."

const CITATION = /\[\d+(\s*,\s*\d+)*\]/

const normalise = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^a-z ]/g, '')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ')

/** The fixed sentence at the start, or anywhere in an answer that cites nothing. */
export function isRefusal(answer: string): boolean {
  const text = normalise(answer)
  const sentence = normalise(NOT_FOUND)
  return text.startsWith(sentence) || (text.includes(sentence) && !CITATION.test(answer))
}
