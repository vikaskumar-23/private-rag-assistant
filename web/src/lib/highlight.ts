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
