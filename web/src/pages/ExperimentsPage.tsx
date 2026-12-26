import { useEffect, useState, type ReactNode } from 'react'
import { api, type Results } from '../api'
import { StatePanel } from '../components/StatePanel'
import { percent, plainModel } from '../lib/format'

export function ExperimentsPage() {
  const [results, setResults] = useState<Results | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.getResults().then(setResults, (e: Error) => setError(e.message))
  }, [])

  return (
    <div className="relative min-h-0 flex-1 overflow-y-auto">
      {!results && !error && <StatePanel kind="loading" title="Loading the results…" />}
      {error && (
        <StatePanel kind="error" title="The results could not be loaded">
          {error}
        </StatePanel>
      )}
      {results && <ExperimentsView results={results} />}
    </div>
  )
}

interface Option {
  name: string
  hits: number
  of: number
  used?: boolean
}

const seconds = (ms: number) => `${(ms / 1000).toFixed(1)} s`
const count = (fraction: number, n: number) => Math.round(fraction * n)

/** One line per option: name, a bar, and "x of n (y%)". The option in use is marked in words. */
function Bars({ options }: { options: Option[] }) {
  return (
    <ul className="mt-3 grid gap-2 text-sm">
      {options.map((o) => (
        <li
          key={o.name}
          className="grid grid-cols-1 items-center gap-x-3 gap-y-1 sm:grid-cols-[minmax(12rem,18rem)_1fr_8.5rem]"
        >
          <span className={o.used ? 'font-semibold' : ''}>
            {o.name}
            {o.used && (
              <span className="ml-2 rounded border border-ink px-1.5 text-xs font-semibold">
                used
              </span>
            )}
          </span>
          <span aria-hidden className="h-3 overflow-hidden rounded-sm bg-mist">
            <span
              className={`block h-full ${o.used ? 'bg-mark outline outline-1 -outline-offset-1 outline-ink' : 'bg-ink-soft'}`}
              style={{ width: `${(o.hits / o.of) * 100}%` }}
            />
          </span>
          <span className={`tabular-nums sm:text-right ${o.used ? 'font-semibold' : ''}`}>
            {o.hits} of {o.of} <span className="text-ink-soft">({percent(o.hits / o.of)})</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

function Stage({
  n,
  title,
  verdict,
  children,
  details,
}: {
  n: number
  title: string
  verdict: string
  children: ReactNode
  details?: ReactNode
}) {
  const id = `stage-${n}`
  return (
    <section
      aria-labelledby={id}
      className="grid gap-x-4 rounded-xl border border-rule bg-paper p-5 sm:grid-cols-[2rem_1fr]"
    >
      <span
        aria-hidden
        className="mb-2 grid size-8 place-items-center rounded-full bg-mist font-semibold text-ink-soft"
      >
        {n}
      </span>
      <div className="min-w-0">
        <h2 id={id} className="text-lg font-semibold">
          {title}
        </h2>
        <p className="mt-1 max-w-[75ch]">{verdict}</p>
        {children}
        {details && (
          <details className="mt-3">
            <summary className="cursor-pointer text-sm font-semibold text-ink-soft">
              Show details
            </summary>
            <div className="mt-2 text-sm">{details}</div>
          </details>
        )}
      </div>
    </section>
  )
}

/** Two options within this many questions of each other are called noise, not a difference. */
const NOISE = 2

export function ExperimentsView({ results }: { results: Results }) {
  const { retrieval: r, threshold: t, answers: a, benchmark: b, burst, latency: lat } = results
  if (!r || !a)
    return <StatePanel kind="error" title="The retrieval and answer reports are missing" />
  const n = r.questions
  const setup = (id: number) => r.setups.find((s) => s.id === id)!
  const app = setup(r.default_setup)
  const vector = setup(1)
  const semantic = setup(2)
  const hybrid = setup(3)
  const hits = (s: { hit_at_5: number }) => count(s.hit_at_5, n)
  const bestFixed = Math.max(...r.chunk_size_sweep.map((s) => count(s.hit_at_5, n)))
  const semanticGap = Math.abs(bestFixed - hits(semantic))
  const refusedRight = count(a.correct_refusal, a.unanswerable)
  const refusedWrong = count(a.false_refusal, a.answerable)
  const items = a.items ?? []
  const unanswerable = items.filter((i) => i.type === 'unanswerable')
  const answerable = items.filter((i) => i.type !== 'unanswerable')
  const stoppedByThreshold = unanswerable.filter((i) => i.refused_before_model).length
  const refusedByModel = unanswerable.filter((i) => i.refused && !i.refused_before_model).length
  const thresholds = Object.entries(t?.by_reranker ?? {})
  const used = thresholds.find(([name]) => name === app.reranker)
  const small = thresholds.find(([name]) => name !== app.reranker)
  const agreement = a.judge_agreement
  const cool = new Map(burst?.models.map((m) => [m.tag, m.tokens_per_s]))
  const extra = results.extra_comparisons
  const keywordOnly = extra?.variants.find((v) => v.id === 'keyword')
  const reworded = results.extra_reworded
  const rewordedKeyword = reworded?.variants.find((v) => v.id === 'keyword')
  const rewordedApp = reworded?.variants.find((v) => v.id === 'app')
  const images = results.images

  const overall = [
    {
      big: percent(a.correctness),
      label: 'Correct answers',
      meta: `${count(a.correctness, a.answerable)} of ${a.answerable} answerable questions`,
    },
    {
      big: percent(app.hit_at_5),
      label: 'Found the right page',
      meta: `${hits(app)} of ${n}, in the 5 passages it reads`,
    },
    {
      big: percent(a.faithfulness),
      label: 'Stuck to the documents',
      meta:
        agreement && agreement.n > 0
          ? agreement.labelled_by === 'second_ai'
            ? `of answers, by a local judge; a second AI agreed on ${Math.round(agreement.overall * agreement.n)} of ${agreement.n} of its marks, no person has checked them`
            : `of answers, checked against ${agreement.n} labelled by a person`
          : 'of answers, by a local judge that has not been checked yet',
    },
    {
      big: `${refusedRight} of ${a.unanswerable}`,
      label: 'Said "I couldn\'t find this" when right to',
      meta: 'questions the documents do not answer',
    },
    {
      big: `${refusedWrong} of ${a.answerable}`,
      label: 'Refused by mistake',
      meta: `${percent(a.false_refusal)} of answerable questions`,
    },
  ]

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 md:px-8">
      <h1 className="text-2xl font-semibold">Experiments</h1>
      <p className="mt-1 max-w-[75ch] text-ink-soft">
        We tried several ways to do each step and kept what answered more questions. Every number
        comes from a script in the repository, run on {a.questions} questions about {r.corpus.pages}{' '}
        pages of {r.corpus.documents} public PDFs.
      </p>

      <section aria-label="Overall" className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
        {overall.map((o) => (
          <div key={o.label} className="rounded-xl border border-rule bg-paper p-4">
            <div className="text-2xl font-semibold tabular-nums">{o.big}</div>
            <div className="mt-1 text-sm font-semibold">{o.label}</div>
            <div className="mt-1 text-sm text-ink-soft">{o.meta}</div>
          </div>
        ))}
      </section>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-semibold text-ink-soft">
          Show details: refusals and answer time
        </summary>
        <div className="mt-2 max-w-[75ch] space-y-2 text-sm text-ink-soft">
          {items.length > 0 && (
            <p>
              Of the {refusedWrong} mistaken refusals,{' '}
              {answerable.filter((i) => i.refused_before_model).length} came from the score
              threshold and {answerable.filter((i) => i.refused && !i.refused_before_model).length}{' '}
              from the model refusing itself.
            </p>
          )}
          {lat && (
            <p>
              Typical time to a full answer on the laptop GPU, questions asked back to back:{' '}
              {seconds(lat.total_ms.p50)} (slowest 1 in 20: {seconds(lat.total_ms.p95)}). About{' '}
              {seconds(lat.rerank_ms.p50)} of it is the re-ranker on the CPU.
              {a.device === 'cpu' && ` CPU only: ${seconds(a.latency_ms.p50)} typical.`}
            </p>
          )}
        </div>
      </details>

      <div className="mt-8 grid gap-4">
        <Stage
          n={1}
          title="Split documents into passages"
          verdict={
            semanticGap <= NOISE
              ? `Semantic chunking did not help (${hits(semantic)} against ${bestFixed} of ${n}), so we kept the simpler fixed-size passages, ${r.best_fixed_size.size} characters long.`
              : `Fixed-size passages found ${bestFixed} of ${n} and semantic ones ${hits(semantic)}.`
          }
          details={
            <table className="w-full tabular-nums">
              <thead className="text-ink-soft">
                <tr>
                  <th className="py-1 text-left font-semibold">Method</th>
                  <th className="py-1 text-right font-semibold">Passages</th>
                  <th className="py-1 text-right font-semibold">MRR</th>
                </tr>
              </thead>
              <tbody>
                {r.chunk_size_sweep.map((s) => (
                  <tr key={s.size} className="border-t border-rule">
                    <td className="py-1">
                      Fixed, {s.size} characters ({s.overlap} overlap)
                    </td>
                    <td className="py-1 text-right">{s.chunks}</td>
                    <td className="py-1 text-right">{s.mrr.toFixed(3)}</td>
                  </tr>
                ))}
                <tr className="border-t border-rule">
                  <td className="py-1">Semantic</td>
                  <td className="py-1 text-right">{semantic.chunks}</td>
                  <td className="py-1 text-right">{semantic.mrr.toFixed(3)}</td>
                </tr>
              </tbody>
            </table>
          }
        >
          <Bars
            options={[
              ...r.chunk_size_sweep.map((s) => ({
                name: `Fixed, ${s.size} characters`,
                hits: count(s.hit_at_5, n),
                of: n,
                used: s.size === r.best_fixed_size.size,
              })),
              { name: 'Semantic (split where the meaning shifts)', hits: hits(semantic), of: n },
            ]}
          />
        </Stage>

        <Stage
          n={2}
          title="Search for passages"
          verdict={`Adding keyword search (BM25) to meaning search found ${hits(hybrid) - hits(vector)} more pages: within noise on its own, but it gives the re-ranker better candidates.`}
        >
          <Bars
            options={[
              { name: 'Meaning only (vector)', hits: hits(vector), of: n },
              { name: 'Keywords + meaning (hybrid)', hits: hits(hybrid), of: n, used: true },
            ]}
          />
        </Stage>

        <Stage
          n={3}
          title="Re-rank the passages"
          verdict={`Re-ranking the hybrid results raised it from ${hits(hybrid)} to ${hits(app)} of ${n}, the biggest step among these three.${lat ? ` It costs about ${seconds(lat.rerank_ms.p50)} per answer on a laptop CPU.` : ''}${keywordOnly ? ` Keywords alone found ${keywordOnly.hits_at_5} of ${n} in the extra run below, too close to call against the app's ${hits(app)}.` : ''}`}
        >
          <Bars
            options={[
              { name: 'No re-ranking', hits: hits(hybrid), of: n },
              ...r.reranker_ablation.map((x) => ({
                name: x.model.includes('MiniLM')
                  ? 'Small re-ranker (MiniLM, 22M parameters)'
                  : 'Larger re-ranker (bge-reranker-base, 278M)',
                hits: count(x.hit_at_5, n),
                of: n,
                used: x.model === app.reranker,
              })),
            ]}
          />
        </Stage>

        {b && (
          <Stage
            n={4}
            title="Write the answer"
            verdict="Qwen 3.5 (4B, 4-bit) answered the most test questions correctly among the models that fit fully on the laptop GPU. The next best was within noise of it, and faster."
            details={
              <>
                <table className="w-full tabular-nums">
                  <thead className="text-ink-soft">
                    <tr>
                      <th className="py-1 text-left font-semibold">Model</th>
                      <th className="py-1 text-right font-semibold">Correct</th>
                      <th className="py-1 text-right font-semibold">Tokens/s, cool start</th>
                      <th className="py-1 text-right font-semibold">Sustained</th>
                      <th className="py-1 text-right font-semibold">On GPU</th>
                    </tr>
                  </thead>
                  <tbody>
                    {b.models.map((m) => (
                      <tr key={m.tag} className="border-t border-rule">
                        <td className="py-1">{plainModel(m.tag)}</td>
                        <td className="py-1 text-right">
                          {count(m.correctness, b.prompts)} of {b.prompts}
                        </td>
                        <td className="py-1 text-right">{cool.get(m.tag)?.toFixed(0) ?? 'n/a'}</td>
                        <td className="py-1 text-right">{m.tokens_per_s.toFixed(0)}</td>
                        <td className="py-1 text-right">{percent(m.gpu_share)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-2 text-ink-soft">
                  Speeds on this laptop ({b.gpu}): from the GPU&apos;s idle temperature, and after
                  minutes of back-to-back questions when the GPU throttles. They describe this
                  laptop, not the models.
                </p>
              </>
            }
          >
            <Bars
              options={b.models
                .filter((m) => m.gpu_share >= 0.99)
                .map((m) => ({
                  name: plainModel(m.tag),
                  hits: count(m.correctness, b.prompts),
                  of: b.prompts,
                  used: m.tag === a.model,
                }))}
            />
          </Stage>
        )}

        {used && (
          <Stage
            n={5}
            title={'Know when to say "I couldn\'t find this"'}
            verdict={`Two layers refuse. If even the best passage scores below a threshold, it refuses before asking the model: in the answer run the threshold stopped ${stoppedByThreshold} of the ${unanswerable.length} unanswerable questions, and the model refused the other ${refusedByModel} itself, so all ${refusedRight} were refused. Tested on held-out questions, the larger re-ranker's threshold alone refused ${count(used[1].cross_validated.correct_refusal, a.unanswerable)} of ${a.unanswerable}, and ${count(used[1].cross_validated.false_refusal, a.answerable)} of ${a.answerable} answerable ones by mistake${small ? `; the small re-ranker's refused ${count(small[1].cross_validated.false_refusal, a.answerable)} by mistake` : ''}.`}
            details={
              <p className="text-ink-soft">
                5-fold cross-validation: the threshold is chosen on four fifths of the questions and
                tested on the rest, so these rates are not tuned on the questions they report.
              </p>
            }
          >
            <Bars
              options={thresholds.map(([name, v]) => ({
                name: `${name.includes('MiniLM') ? 'Small' : 'Larger'} re-ranker: answerable refused by mistake`,
                hits: count(v.cross_validated.false_refusal, a.answerable),
                of: a.answerable,
                used: name === app.reranker,
              }))}
            />
          </Stage>
        )}

        {extra && (
          <Stage
            n={6}
            title="More comparisons"
            verdict={`Run again on ${extra.where}, quality only; the app's own setup is included so the rows compare fairly. Nothing beat it by more than two questions, so it stays.${keywordOnly ? ` Keywords alone came within one question of it (${keywordOnly.hits_at_5} against ${extra.variants.find((v) => v.id === 'app')?.hits_at_5} of ${extra.questions}), too close to call` : ''}${reworded && rewordedKeyword && rewordedApp ? `. With the same questions reworded the way a newcomer would ask, keywords alone fell to ${rewordedKeyword.hits_at_5} and the app found ${rewordedApp.hits_at_5}: the original questions had favoured keywords, and by the rule written before that run hybrid search with re-ranking stays. The reworded set was written by an AI agent; for people who ask in their own words, ${rewordedApp.hits_at_5} of ${reworded.questions} is the fairer number for the app.` : '.'}`}
          >
            <Bars
              options={extra.variants.map((v) => ({
                name: v.name,
                hits: v.hits_at_5,
                of: extra.questions,
                used: v.id === 'app',
              }))}
            />
            {reworded && (
              <>
                <h3 className="mt-5 text-sm font-semibold">
                  The same questions, reworded the way a newcomer would ask (written by an AI agent)
                </h3>
                <Bars
                  options={reworded.variants.map((v) => ({
                    name: v.name,
                    hits: v.hits_at_5,
                    of: reworded.questions,
                    used: v.id === 'app',
                  }))}
                />
              </>
            )}
          </Stage>
        )}

        {images && (
          <Stage
            n={extra ? 7 : 6}
            title="Images as documents"
            verdict={`${images.images} pages with tables were turned into images and described by the local vision model. Questions found the right image in the top 5 for ${images.hits_at_5} of ${images.questions}. With only ${images.images} images to choose from this is an easy test: it shows the descriptions carry the tables' text, not that image search matches text search. Run on ${images.where}; not part of the 63-question results.`}
          >
            <Bars
              options={[
                {
                  name: 'Right image in the top 5',
                  hits: images.hits_at_5,
                  of: images.questions,
                  used: true,
                },
              ]}
            />
          </Stage>
        )}
      </div>

      <p className="mt-8 max-w-[75ch] border-l-2 border-rule pl-3 text-sm text-ink-soft">
        Right page means a passage from the page that answers the question is among the 5 passages
        the model reads. A gap of one or two questions out of {n} is within noise. All choices were
        made on these same questions, which were drafted by an AI agent and checked against the
        source pages by a second AI, not by a person, so the numbers are optimistic. The judge that
        marks answers is a local model from the same family as the answer model, and it passed two
        unsupported extra claims that the second AI caught.
      </p>
    </div>
  )
}
