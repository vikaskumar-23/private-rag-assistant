import { AudioLines, SearchX } from 'lucide-react'
import { useMemo } from 'react'
import Markdown, { type Components } from 'react-markdown'
import type { Citation, MessageKind } from '../api'
import { citationNumber, linkCitations } from '../lib/citations'
import { useImageSrc } from '../hooks/useImageSrc'

interface QuestionProps {
  content: string
  kind: MessageKind
  imageUrl: string | null
}

export function Question({ content, kind, imageUrl }: QuestionProps) {
  // blob: URLs are already local (a just-attached image); API URLs may need the sign-in headers.
  const fetched = useImageSrc(imageUrl && !imageUrl.startsWith('blob:') ? imageUrl : null)
  const src = imageUrl?.startsWith('blob:') ? imageUrl : fetched
  return (
    <div className="space-y-2">
      <h2 className="sr-only">Your question</h2>
      {src && (
        <img
          src={src}
          alt="Attachment sent with this question"
          className="max-h-56 rounded-lg border border-rule object-contain"
        />
      )}
      <p className="whitespace-pre-wrap text-lg font-semibold leading-snug">{content}</p>
      {kind === 'voice' && (
        <p className="flex items-center gap-1.5 text-sm text-ink-soft">
          <AudioLines aria-hidden className="size-4.5" />
          Asked by voice
        </p>
      )}
    </div>
  )
}

interface AnswerProps {
  content: string
  citations: Citation[]
  refused: boolean
  streaming?: boolean
  onOpenCitation: (citation: Citation) => void
}

export function Answer({ content, citations, refused, streaming, onOpenCitation }: AnswerProps) {
  const byNumber = useMemo(() => new Map(citations.map((c) => [c.n, c])), [citations])
  // Stable renderer: a new `components` object every render would make React remount the
  // citation buttons, and focus could not return to the one that opened the source drawer.
  const components = useMemo<Components>(
    () => ({
      a: ({ href, children }) => {
        const citation = byNumber.get(citationNumber(href) ?? -1)
        if (!citation) return <span>{children}</span>
        return <CitationChip citation={citation} onOpen={() => onOpenCitation(citation)} />
      },
    }),
    [byNumber, onOpenCitation],
  )

  if (refused) {
    return (
      <div className="flex items-start gap-2.5 rounded-lg bg-mist px-4 py-3">
        <SearchX aria-hidden className="mt-0.5 size-4.5 shrink-0 text-ink-soft" />
        <p>{content}</p>
      </div>
    )
  }

  return (
    <div>
      <h2 className="sr-only">Answer</h2>
      <div className="prose-answer max-w-[68ch] leading-7" aria-busy={streaming}>
        {/* No images: text in a document could otherwise make the browser call another site. */}
        <Markdown components={components} disallowedElements={['img']}>
          {linkCitations(content, new Set(byNumber.keys()))}
        </Markdown>
        {streaming && (
          <span
            aria-hidden
            className="ml-0.5 inline-block h-4 w-2 animate-pulse bg-ink-soft align-middle"
          />
        )}
      </div>
      {citations.length > 0 && (
        <div className="mt-4">
          <h3 className="mb-1.5 text-sm text-ink-soft">Sources</h3>
          <ul className="flex flex-wrap gap-2">
            {citations.map((c) => (
              <li key={c.n}>
                <button
                  type="button"
                  onClick={() => onOpenCitation(c)}
                  className="flex items-center gap-2 rounded-md border border-rule bg-paper py-1 pl-1 pr-2.5 text-sm hover:border-ink"
                >
                  <span className="grid size-5 place-items-center rounded bg-mark text-xs font-semibold text-on-mark">
                    {c.n}
                  </span>
                  <span>
                    {c.filename}, page {c.page}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function CitationChip({ citation, onOpen }: { citation: Citation; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="mx-0.5 inline-grid h-5 min-w-5 place-items-center rounded bg-mark px-1 text-on-mark align-[0.1em] text-xs font-semibold leading-none hover:outline hover:outline-1 hover:outline-ink"
    >
      {citation.n}
      <span className="sr-only">
        {' '}
        (source: {citation.filename}, page {citation.page})
      </span>
    </button>
  )
}
