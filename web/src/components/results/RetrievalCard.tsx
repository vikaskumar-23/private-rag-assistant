import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { RetrievalReport, RetrievalSetup, ThresholdReport } from '../../api'
import { percent } from '../../lib/format'
import { Card, NotMeasured, Swatch } from './Card'

const INK = 'var(--color-ink)'
const MARK = '#ffe45c'

const shortName = (s: RetrievalSetup) =>
  `${s.id}. ${s.chunking === 'fixed' ? 'Fixed' : 'Semantic'} + ${s.mode}${s.reranker ? ' + rerank' : ''}`

function MetricPanel({
  title,
  metric,
  setups,
  highlight,
}: {
  title: string
  metric: 'hit_at_5' | 'mrr'
  setups: RetrievalSetup[]
  highlight: number | null
}) {
  const data = setups.map((s) => ({ name: shortName(s), id: s.id, value: s[metric] }))
  return (
    <figure>
      <figcaption className="mb-2 font-semibold">{title}</figcaption>
      <div className="h-52" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            accessibilityLayer={false}
            data={data}
            layout="vertical"
            margin={{ left: 0, right: 48, top: 0, bottom: 0 }}
          >
            <XAxis type="number" domain={[0, 1]} hide />
            <YAxis
              type="category"
              dataKey="name"
              width={168}
              tickLine={false}
              axisLine={false}
              tick={{ fill: INK, fontSize: 13 }}
            />
            <Tooltip
              cursor={{ fill: 'var(--color-mist)' }}
              formatter={(v) => [Number(v).toFixed(3), title]}
            />
            <Bar dataKey="value" barSize={18} radius={[0, 4, 4, 0]} isAnimationActive={false}>
              {data.map((d) => (
                <Cell
                  key={d.id}
                  fill={d.id === highlight ? MARK : INK}
                  stroke={d.id === highlight ? INK : 'none'}
                />
              ))}
              <LabelList
                dataKey="value"
                position="right"
                formatter={(v) => Number(v).toFixed(3)}
                style={{ fill: INK, fontSize: 13, fontWeight: 600 }}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  )
}

export function RetrievalCard({
  report,
  threshold,
}: {
  report: RetrievalReport | null
  threshold: ThresholdReport | null
}) {
  if (!report) {
    return (
      <Card title="Retrieval" summary="How often the right page reaches the top five passages.">
        <NotMeasured what="Retrieval" />
      </Card>
    )
  }
  const highlight = report.default_setup
  return (
    <Card
      title="Retrieval"
      summary={`How often a passage from the right page is in the top five, for ${report.questions} answerable questions over ${report.corpus.pages} pages in ${report.corpus.documents} public PDFs. MRR rewards putting it first.`}
    >
      <div className="grid gap-8 lg:grid-cols-2">
        <MetricPanel
          title="Hit rate at 5"
          metric="hit_at_5"
          setups={report.setups}
          highlight={highlight}
        />
        <MetricPanel
          title="Mean reciprocal rank"
          metric="mrr"
          setups={report.setups}
          highlight={highlight}
        />
      </div>
      {highlight !== null && (
        <p className="mt-3 flex items-center gap-2 text-sm text-ink-soft">
          <Swatch highlighted /> The setup the app uses
        </p>
      )}

      <details className="mt-6 rounded-lg border border-rule">
        <summary className="cursor-pointer px-4 py-3 font-semibold">
          Numbers and supporting experiments
        </summary>
        <div
          className="relative space-y-6 overflow-x-auto px-4 pb-5"
          tabIndex={0}
          role="region"
          aria-label="Retrieval numbers"
        >
          <table className="w-full text-left text-sm tabular-nums">
            <caption className="py-2 text-left font-semibold">
              Retrieval setups (ranks measured over the top {report.depth})
            </caption>
            <thead className="text-ink-soft">
              <tr>
                <th scope="col" className="py-1.5 pr-4 font-semibold">
                  Setup
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Hit@1
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Hit@5
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  MRR
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Chunks
                </th>
                <th scope="col" className="py-1.5 text-right font-semibold">
                  Median latency
                </th>
              </tr>
            </thead>
            <tbody>
              {report.setups.map((s) => (
                <tr key={s.id} className="border-t border-rule">
                  <th scope="row" className="py-1.5 pr-4 font-normal">
                    {s.name}
                  </th>
                  <td className="py-1.5 pr-4 text-right">{percent(s.hit_at_1)}</td>
                  <td className="py-1.5 pr-4 text-right">{percent(s.hit_at_5)}</td>
                  <td className="py-1.5 pr-4 text-right">{s.mrr.toFixed(3)}</td>
                  <td className="py-1.5 pr-4 text-right">{s.chunks}</td>
                  <td className="py-1.5 text-right">{s.latency_ms_p50} ms</td>
                </tr>
              ))}
            </tbody>
          </table>

          <table className="w-full text-left text-sm tabular-nums">
            <caption className="py-2 text-left font-semibold">
              Reranker comparison (best chunks + hybrid search)
            </caption>
            <thead className="text-ink-soft">
              <tr>
                <th scope="col" className="py-1.5 pr-4 font-semibold">
                  Cross-encoder
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Hit@5
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  MRR
                </th>
                <th scope="col" className="py-1.5 text-right font-semibold">
                  Median latency
                </th>
              </tr>
            </thead>
            <tbody>
              {report.reranker_ablation.map((r) => (
                <tr key={r.model} className="border-t border-rule">
                  <th scope="row" className="py-1.5 pr-4 font-normal">
                    {r.model}
                  </th>
                  <td className="py-1.5 pr-4 text-right">{percent(r.hit_at_5)}</td>
                  <td className="py-1.5 pr-4 text-right">{r.mrr.toFixed(3)}</td>
                  <td className="py-1.5 text-right">{r.latency_ms_p50} ms</td>
                </tr>
              ))}
            </tbody>
          </table>

          <table className="w-full text-left text-sm tabular-nums">
            <caption className="py-2 text-left font-semibold">
              Fixed-size chunks: size sweep (vector search)
            </caption>
            <thead className="text-ink-soft">
              <tr>
                <th scope="col" className="py-1.5 pr-4 font-semibold">
                  Size / overlap (characters)
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Chunks
                </th>
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Hit@5
                </th>
                <th scope="col" className="py-1.5 text-right font-semibold">
                  MRR
                </th>
              </tr>
            </thead>
            <tbody>
              {report.chunk_size_sweep.map((s) => (
                <tr key={s.size} className="border-t border-rule">
                  <th scope="row" className="py-1.5 pr-4 font-normal">
                    {s.size} / {s.overlap}
                  </th>
                  <td className="py-1.5 pr-4 text-right">{s.chunks}</td>
                  <td className="py-1.5 pr-4 text-right">{percent(s.hit_at_5)}</td>
                  <td className="py-1.5 text-right">{s.mrr.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {threshold && (
            <p className="text-sm leading-6">
              <span className="font-semibold">Refusal threshold.</span> With {threshold.reranker},
              refusing without calling the model whenever the best rerank score is below{' '}
              {threshold.chosen.threshold.toFixed(2)} turns away{' '}
              {percent(threshold.chosen.correct_refusal)} of the {threshold.unanswerable}{' '}
              unanswerable questions and {percent(threshold.chosen.false_refusal)} of the{' '}
              {threshold.answerable} answerable ones. Picked on held-out folds (
              {threshold.cross_validated.folds}-fold), the rates are{' '}
              {percent(threshold.cross_validated.correct_refusal)} and{' '}
              {percent(threshold.cross_validated.false_refusal)}. The threshold the app actually
              used for the answer evaluation is listed under Answers.
            </p>
          )}
        </div>
      </details>
    </Card>
  )
}
