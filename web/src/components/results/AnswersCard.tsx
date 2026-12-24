import type { AnswersReport, LatencyReport, Percentiles } from '../../api'
import { percent, shortDateTime } from '../../lib/format'
import { Card, NotMeasured } from './Card'

function Figure({ value, label, detail }: { value: string; label: string; detail: string }) {
  return (
    <div>
      <dt className="font-semibold">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd>
      <dd className="mt-1 text-sm text-ink-soft">{detail}</dd>
    </div>
  )
}

const seconds = (p: Percentiles) =>
  `${(p.p50 / 1000).toFixed(1)} s / ${(p.p95 / 1000).toFixed(1)} s`

export function AnswersCard({
  report,
  latency = null,
}: {
  report: AnswersReport | null
  latency?: LatencyReport | null
}) {
  if (!report) {
    return (
      <Card
        title="Answers"
        summary="Whether answers stay faithful to the passages and refuse when they should."
      >
        <NotMeasured what="Answer quality" />
      </Card>
    )
  }
  const agreement = report.judge_agreement
  const sameFamily = report.model.split(':')[0] === report.judge_model.split(':')[0]
  return (
    <Card
      title="Answers"
      summary={`Every test question answered end to end by ${report.model}, then marked by a local judge model (${report.judge_model}${sameFamily ? ', the same model family, so its marks may be generous' : ''}). ${
        agreement && agreement.n
          ? `Its verdicts were checked against ${agreement.n} answers labelled by a person.`
          : 'Its verdicts have not been checked against human labels yet.'
      }`}
    >
      <dl className="grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
        <Figure
          value={percent(report.faithfulness)}
          label="Faithful to the passages"
          detail={`of answered questions, judged against the retrieved text`}
        />
        <Figure
          value={percent(report.correctness)}
          label="Correct"
          detail={`of ${report.answerable} answerable questions, against the reference answer`}
        />
        <Figure
          value={percent(report.correct_refusal)}
          label="Correct refusals"
          detail={`of ${report.unanswerable} questions the documents cannot answer`}
        />
        <Figure
          value={percent(report.false_refusal)}
          label="Refused but answerable"
          detail={`of ${report.answerable} answerable questions`}
        />
        <Figure
          value={agreement && agreement.n ? percent(agreement.overall) : 'Not validated yet'}
          label="Judge agreement"
          detail={
            agreement && agreement.n
              ? `with ${agreement.n} answers labelled by a person`
              : 'needs 30 answers labelled by a person'
          }
        />
        {latency && latency.reached_model > 0 ? (
          <Figure
            value={seconds(latency.total_ms)}
            label="Time to full answer"
            detail={`median and 95th percentile ${latency.device === 'gpu' ? 'on the GPU' : 'on the CPU'}, questions back to back, including retrieval and the reranker on the CPU (${(latency.rerank_ms.p50 / 1000).toFixed(1)} s of it); first word after ${(latency.first_token_ms.p50 / 1000).toFixed(1)} s${report.device === 'cpu' ? `; CPU only: ${seconds(report.latency_ms)}` : ''}`}
          />
        ) : (
          <Figure
            value={seconds(report.latency_ms)}
            label="Time to full answer"
            detail={`median and 95th percentile${report.device === 'cpu' ? ', CPU only' : ''}, including retrieval`}
          />
        )}
      </dl>
      <p className="mt-6 text-sm text-ink-soft">
        Last run {shortDateTime(report.generated_at)}
        {report.git_commit ? ` at commit ${report.git_commit}` : ''}. Pipeline:{' '}
        {report.pipeline.chunking} chunks, {report.pipeline.mode} search
        {report.pipeline.reranker ? `, reranked by ${report.pipeline.reranker}` : ''}, top{' '}
        {report.pipeline.top_k} passages
        {report.pipeline.refusal_threshold !== null
          ? `, refusal threshold ${report.pipeline.refusal_threshold.toFixed(2)}`
          : ''}
        .
      </p>
    </Card>
  )
}
