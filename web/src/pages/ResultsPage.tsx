import { useEffect, useState } from 'react'
import { api, type Results } from '../api'
import { StatePanel } from '../components/StatePanel'
import { AnswersCard } from '../components/results/AnswersCard'
import { ModelsCard } from '../components/results/ModelsCard'
import { RetrievalCard } from '../components/results/RetrievalCard'

export function ResultsPage() {
  const [results, setResults] = useState<Results | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getResults().then(setResults, (e: Error) => setError(e.message))
  }, [])

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 py-8 md:px-8">
        <h1 className="text-xl font-semibold">Results</h1>
        <p className="mt-1 max-w-[70ch] text-ink-soft">
          Every number here comes from a report in <code>api/reports/</code>, written by the
          evaluation scripts on a fixed, public test set. Run them again with{' '}
          <code className="rounded bg-mist px-1.5 py-0.5">uv run python -m evals.reproduce</code>.
        </p>
        <p className="mt-2 max-w-[70ch] text-ink-soft">
          The 78 questions were drafted with AI assistance from the documents and have not yet been
          reviewed by a person. Chunking, search mode, reranker and refusal threshold were chosen on
          the same questions, so these figures are optimistic.
        </p>
        {!results && !error && <StatePanel kind="loading" title="Loading reports…" />}
        {error && (
          <StatePanel kind="error" title="The reports could not be loaded">
            {error}
          </StatePanel>
        )}
        {results && (
          <div className="mt-8 space-y-8">
            <RetrievalCard report={results.retrieval} threshold={results.threshold} />
            <ModelsCard
              report={results.benchmark}
              chosen={results.answers?.model ?? null}
              burst={results.burst}
            />
            <AnswersCard report={results.answers} latency={results.latency} />
          </div>
        )}
      </div>
    </div>
  )
}
