import {
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts'
import type { BenchmarkModel, BenchmarkReport, BurstReport } from '../../api'
import { percent } from '../../lib/format'
import { Card, NotMeasured } from './Card'

const INK = 'var(--color-ink)'
const MARK = '#ffe45c'

const label = (m: BenchmarkModel) => `${m.family} ${m.quantization.replace('_K_M', '')}`

interface DotProps {
  cx?: number
  cy?: number
  size?: number
  payload?: BenchmarkModel & { chosen: boolean }
}

/** Q4 filled, Q8 hollow; the model the app uses wears the highlighter. */
function Dot({ cx = 0, cy = 0, size = 64, payload }: DotProps) {
  const r = Math.sqrt(size / Math.PI)
  const q8 = payload?.quantization.toUpperCase().startsWith('Q8')
  const fill = payload?.chosen ? MARK : q8 ? 'var(--color-paper)' : INK
  return <circle cx={cx} cy={cy} r={r} fill={fill} stroke={INK} strokeWidth={2} />
}

export function ModelsCard({
  report,
  chosen,
  burst = null,
}: {
  report: BenchmarkReport | null
  chosen: string | null
  burst?: BurstReport | null
}) {
  if (!report) {
    return (
      <Card
        title="Models"
        summary="Speed, memory and answer quality of local models on the same laptop."
      >
        <NotMeasured what="The model benchmark" />
      </Card>
    )
  }
  const cool = new Map(burst?.models.map((m) => [m.tag, m.tokens_per_s]))
  const data = report.models.map((m) => ({
    ...m,
    chosen: m.tag === chosen,
    quality: m.correctness * 100,
  }))
  return (
    <Card
      title="Models"
      summary={`${report.models.length} model builds on ${report.gpu}: sustained generation speed (all runs back to back) against the share of ${report.prompts} test questions answered correctly. Circle area is GPU memory used. This laptop's GPU throttles at about 90 C, so the speeds describe this laptop, not the models${burst ? `; the cool-start column is the first ${burst.prompts} prompts, starting from the GPU's idle temperature (about ${Math.round(Math.min(...burst.models.flatMap((m) => m.gpu_before.gpu_temperature_c ?? [])))} C)` : ''}.`}
    >
      <figure>
        <div className="h-80" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart
              accessibilityLayer={false}
              margin={{ top: 16, right: 88, bottom: 24, left: 8 }}
            >
              <CartesianGrid stroke="var(--color-mist)" />
              <XAxis
                type="number"
                dataKey="tokens_per_s"
                name="Sustained tokens per second"
                tick={{ fill: 'var(--color-ink-soft)', fontSize: 12 }}
                label={{
                  value: 'Sustained tokens per second',
                  position: 'bottom',
                  offset: 4,
                  fill: 'var(--color-ink-soft)',
                  fontSize: 13,
                }}
              />
              <YAxis
                type="number"
                dataKey="quality"
                name="Correct answers"
                unit="%"
                domain={[50, 100]}
                ticks={[50, 60, 70, 80, 90, 100]}
                tick={{ fill: 'var(--color-ink-soft)', fontSize: 12 }}
                width={48}
              />
              <ZAxis
                type="number"
                dataKey="vram_gb"
                range={[60, 600]}
                name="GPU memory"
                unit=" GB"
              />
              <Tooltip
                cursor={{ strokeDasharray: '3 3' }}
                formatter={(value, name) => [
                  typeof value === 'number' ? value.toFixed(1) : value,
                  name,
                ]}
                labelFormatter={() => ''}
              />
              <Scatter data={data} shape={<Dot />} isAnimationActive={false}>
                <LabelList
                  dataKey={(d: unknown) => label(d as BenchmarkModel)}
                  position="right"
                  offset={10}
                  style={{ fill: INK, fontSize: 12 }}
                />
              </Scatter>
            </ScatterChart>
          </ResponsiveContainer>
        </div>
        <figcaption className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-ink-soft">
          <span className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-3 rounded-full bg-ink" /> 4-bit (Q4_K_M)
          </span>
          <span className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-3 rounded-full border-2 border-ink" />{' '}
            8-bit (Q8_0)
          </span>
          {chosen && (
            <span className="flex items-center gap-1.5">
              <span
                aria-hidden
                className="inline-block size-3 rounded-full border-2 border-ink bg-mark"
              />{' '}
              The app’s default model
            </span>
          )}
        </figcaption>
      </figure>

      <div
        className="relative mt-6 overflow-x-auto"
        tabIndex={0}
        role="region"
        aria-label="Model benchmark table"
      >
        <table className="w-full text-left text-sm tabular-nums">
          <caption className="sr-only">Model benchmark</caption>
          <thead className="text-ink-soft">
            <tr>
              <th scope="col" className="py-1.5 pr-4 font-semibold">
                Model
              </th>
              {burst && (
                <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                  Cool start tok/s
                </th>
              )}
              <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                Sustained tok/s
              </th>
              <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                First token (p50 / p95)
              </th>
              <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                GPU memory
              </th>
              <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                On GPU
              </th>
              <th scope="col" className="py-1.5 pr-4 text-right font-semibold">
                Faithful
              </th>
              <th scope="col" className="py-1.5 text-right font-semibold">
                Correct
              </th>
            </tr>
          </thead>
          <tbody>
            {report.models.map((m) => (
              <tr
                key={m.tag}
                className={`border-t border-rule ${m.tag === chosen ? 'bg-mark-soft' : ''}`}
              >
                <th scope="row" className="py-1.5 pr-4 font-normal">
                  {m.tag}
                  {m.tag === chosen && <span className="sr-only"> (default)</span>}
                </th>
                {burst && (
                  <td className="py-1.5 pr-4 text-right">{cool.get(m.tag)?.toFixed(1) ?? 'n/a'}</td>
                )}
                <td className="py-1.5 pr-4 text-right">{m.tokens_per_s.toFixed(1)}</td>
                <td className="py-1.5 pr-4 text-right">
                  {Math.round(m.ttft_ms_p50)} / {Math.round(m.ttft_ms_p95)} ms
                </td>
                <td className="py-1.5 pr-4 text-right">{m.vram_gb.toFixed(1)} GB</td>
                <td className="py-1.5 pr-4 text-right">{percent(m.gpu_share)}</td>
                <td className="py-1.5 pr-4 text-right">{percent(m.faithfulness)}</td>
                <td className="py-1.5 text-right">{percent(m.correctness)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
