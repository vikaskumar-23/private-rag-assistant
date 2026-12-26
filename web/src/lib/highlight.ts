/**
 * Locates a chunk inside the page text it came from. Chunks are stored with all whitespace
 * collapsed to single spaces, while page text keeps its line breaks, so match on a
 * whitespace-collapsed copy and map the offsets back.
 */
export function findPassage(page: string, passage: string): { start: number; end: number } | null {
  const target = passage.split(/\s+/).filter(Boolean).join(' ')
  if (!target) return null
  let flat = ''
  const origin: number[] = []
  for (let i = 0; i < page.length; i++) {
    const isSpace = /\s/.test(page[i]!)
    if (isSpace && (flat.endsWith(' ') || flat === '')) continue
    flat += isSpace ? ' ' : page[i]
    origin.push(i)
  }
  const at = flat.indexOf(target)
  if (at === -1) return null
  return { start: origin[at]!, end: origin[at + target.length - 1]! + 1 }
}

const words = (s: string) => new Set(s.toLowerCase().match(/[a-z0-9$]{3,}/g) ?? [])

/** The sentence of a passage that shares the most words with the answer: shown strongest. */
export function strongestSentence(
  passage: string,
  answer: string,
): { start: number; end: number } | null {
  const wanted = words(answer)
  let best: { start: number; end: number; score: number } | null = null
  for (const m of passage.matchAll(/[^.!?;]+[.!?;]?/g)) {
    const text = m[0]
    const score = [...words(text)].filter((w) => wanted.has(w)).length
    const lead = text.length - text.trimStart().length
    if (score > (best?.score ?? 0))
      best = { start: m.index + lead, end: m.index + text.trimEnd().length, score }
  }
  return best && { start: best.start, end: best.end }
}
