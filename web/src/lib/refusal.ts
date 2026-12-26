// Same rule as is_refusal() in api/app/rag/prompt.py.
export const NOT_FOUND = "I couldn't find this in your documents."

const normalise = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^a-z ]/g, '')
    .split(/\s+/)
    .filter(Boolean)
    .join(' ')

export const isRefusal = (answer: string) => normalise(answer).startsWith(normalise(NOT_FOUND))
