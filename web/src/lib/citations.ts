const MARKER = /\[(\d+(?:\s*,\s*\d+)*)\]/g

/** Rewrites [n] and [n, m] markers as markdown links (#cite-n) when n is a known citation. */
export function linkCitations(markdown: string, known: Set<number>): string {
  return markdown.replace(MARKER, (whole, group: string) => {
    const numbers = group.split(',').map((n) => Number(n.trim()))
    if (!numbers.some((n) => known.has(n))) return whole
    return numbers.map((n) => (known.has(n) ? `[${n}](#cite-${n})` : `[${n}]`)).join('')
  })
}

export function citationNumber(href: string | undefined): number | null {
  const match = href?.match(/^#cite-(\d+)$/)
  return match ? Number(match[1]) : null
}
