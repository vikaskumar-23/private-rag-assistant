import type { ReactNode } from 'react'

interface Props {
  title: string
  summary: ReactNode
  children: ReactNode
}

export function Card({ title, summary, children }: Props) {
  const id = `card-${title.toLowerCase().replace(/\W+/g, '-')}`
  return (
    <section aria-labelledby={id} className="rounded-xl border border-rule bg-paper p-5 md:p-7">
      <h2 id={id} className="text-lg font-semibold">
        {title}
      </h2>
      <p className="mt-1 max-w-[70ch] text-ink-soft">{summary}</p>
      <div className="mt-6">{children}</div>
    </section>
  )
}

export function NotMeasured({ what }: { what: string }) {
  return (
    <p className="rounded-lg bg-mist px-4 py-3 text-ink-soft">
      {what} has not been measured yet. Run{' '}
      <code className="rounded bg-paper px-1.5 py-0.5 text-ink">
        uv run python -m evals.reproduce
      </code>{' '}
      in <code className="rounded bg-paper px-1.5 py-0.5 text-ink">api/</code> to produce the
      report.
    </p>
  )
}

export function Swatch({ highlighted }: { highlighted?: boolean }) {
  return (
    <span
      aria-hidden
      className={`inline-block size-3 rounded-sm ${highlighted ? 'border border-ink bg-mark' : 'bg-ink'}`}
    />
  )
}
