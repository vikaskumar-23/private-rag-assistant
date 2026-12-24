const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString()

export function dayLabel(iso: string, now = new Date()): string {
  const date = new Date(iso)
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (sameDay(date, now)) return 'Today'
  if (sameDay(date, yesterday)) return 'Yesterday'
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

export function groupByDay<T extends { created_at: string }>(
  items: T[],
  now = new Date(),
): { label: string; items: T[] }[] {
  const groups: { label: string; items: T[] }[] = []
  for (const item of items) {
    const label = dayLabel(item.created_at, now)
    const last = groups.at(-1)
    if (last?.label === label) last.items.push(item)
    else groups.push({ label, items: [item] })
  }
  return groups
}

export function formatBytes(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`
  return `${Math.round(bytes / 1e3)} KB`
}

export function percent(fraction: number): string {
  const value = fraction * 100
  return `${Number.isInteger(value) ? value : value.toFixed(1)}%`
}

export function shortDateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** "qwen3.5:4b-q4_K_M" -> "Qwen 3.5, 4B, 4-bit": model tags in plain words. */
export function plainModel(tag: string): string {
  const [name = tag, variant = ''] = tag.split(':')
  const families: Record<string, string> = {
    'qwen3.5': 'Qwen 3.5',
    'ministral-3': 'Ministral 3',
    'llama3.2': 'Llama 3.2',
  }
  const size = variant.match(/(\d+)b/)?.[1]
  const bits = /q8/i.test(variant) ? '8-bit' : /q4/i.test(variant) ? '4-bit' : ''
  return [families[name] ?? name, size && `${size}B`, bits].filter(Boolean).join(', ')
}
