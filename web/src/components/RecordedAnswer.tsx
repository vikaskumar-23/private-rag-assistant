import type { Citation } from '../api'
import { Answer, Question } from './MessageItem'

interface Props {
  question: string
  answer: string
  citations: Citation[]
  recordedAt: string
  /** Set when the live answer cannot come today (the daily GPU limit). */
  liveReturnsAt?: string
  onOpenCitation: (citation: Citation) => void
}

/** A saved answer to a sample question, shown at once while the GPU starts (or after today's GPU
 * time is used up). Labelled so nobody mistakes it for a live answer. */
export function RecordedAnswer({
  question,
  answer,
  citations,
  recordedAt,
  liveReturnsAt,
  onOpenCitation,
}: Props) {
  const day = new Date(recordedAt).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
  return (
    <section
      aria-labelledby="recorded-heading"
      data-answer="recorded"
      className="relative mx-auto mt-3 max-h-[40vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-rule px-4 py-3 md:px-6"
    >
      <h2 id="recorded-heading" className="text-sm font-semibold">
        Recorded answer
      </h2>
      <p className="mb-3 text-sm text-ink-soft">
        Saved on {day} with the same model and sample documents.{' '}
        {liveReturnsAt
          ? `Live answers return at ${liveReturnsAt}.`
          : 'The live answer replaces it as soon as the GPU is ready.'}
      </p>
      <Question content={question} kind="text" imageUrl={null} />
      <div className="mt-3">
        <Answer
          content={answer}
          citations={citations}
          refused={false}
          onOpenCitation={onOpenCitation}
        />
      </div>
    </section>
  )
}
