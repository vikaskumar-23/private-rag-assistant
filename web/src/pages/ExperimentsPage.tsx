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
  verdict: ReactNode
  children?: ReactNode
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
              Details
            </summary>
            <div className="mt-2 text-sm">{details}</div>
          </details>
        )}
      </div>
    </section>
  )
}

/** What the model reads for each question, by the ids in evals/run_hr.py. */
const READS: Record<string, string> = {
  app: 'The matching passages only',
  'app-near1': 'With the passage before and after',
  'app-near2': 'With two passages before and after',
  'app-800': 'Passages of 800 characters',
  'app-1200': 'Passages of 1,200 characters',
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
  const agreement = a.judge_agreement
  const cool = new Map(burst?.models.map((m) => [m.tag, m.tokens_per_s]))
  const extra = results.extra_comparisons
  const keywordOnly = extra?.variants.find((v) => v.id === 'keyword')
  const reworded = results.extra_reworded
  const rewordedKeyword = reworded?.variants.find((v) => v.id === 'keyword')
  const rewordedApp = reworded?.variants.find((v) => v.id === 'app')
  const images = results.images
  const choose = results.hr_choose
  const final = results.hr_report
  const plain = final?.answers.find((x) => x.id === 'app')
  const longer = final?.answers.find((x) => x.id === final.winner)
  const publicSearch = (id: string) => final?.search.find((x) => x.id === id)
  const reranked = publicSearch('app')
  const notReranked = publicSearch('hybrid')
  const step = plain && longer ? 1 : 0
  const extraVerdict =
    "Nothing found the right page more often than the app's setup, so it stays." +
    (keywordOnly && extra
      ? ` Keywords alone came close (${keywordOnly.hits_at_5} against ${extra.variants.find((v) => v.id === 'app')?.hits_at_5} of ${extra.questions}, too close to call).`
      : '') +
    (reworded && rewordedKeyword && rewordedApp
      ? ` With the questions reworded, keywords alone fell to ${rewordedKeyword.hits_at_5} and the app found ${rewordedApp.hits_at_5} of ${reworded.questions}: the fairer number for people who ask in their own words.`
      : '')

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
            ? 'of answers, marked by a local AI judge, not a person'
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
        Several ways to do each step, tested on {a.questions} questions about {r.corpus.pages} pages
        of {r.corpus.documents} public PDFs
        {plain &&
          choose?.answers[0] &&
          `, and on ${plain.questions + choose.answers[0].questions} questions from a public data set`}
        . A gap of one or two questions is within noise.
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
          How to read these numbers
        </summary>
        <div className="mt-2 max-w-[75ch] space-y-2 text-sm text-ink-soft">
          <p>
            Right page: a passage from the page that answers the question is among the 5 the model
            reads. Every number comes from a script in the repository.
          </p>
          <p>
            The numbers are optimistic: all choices except the text around each match were made on
            these same questions. An AI agent drafted the questions, and a second AI, not a person,
            checked them against the source pages.
          </p>
          <p>
            The judge is a local model from the same family as the answer model.
            {agreement && agreement.n > 0 && agreement.labelled_by === 'second_ai' && (
              <>
                {' '}
                A second AI agreed on {Math.round(agreement.overall * agreement.n)} of {agreement.n}{' '}
                of its marks, no person has checked them.
              </>
            )}
          </p>
          {items.some((i) => i.refused_before_model) && (
            <p>
              Of the {refusedWrong} mistaken refusals,{' '}
              {answerable.filter((i) => i.refused_before_model).length} came from the score
              threshold and {answerable.filter((i) => i.refused && !i.refused_before_model).length}{' '}
              from the model refusing itself.
            </p>
          )}
          {lat && (
            <p>
              Typical full answer on the laptop GPU, questions back to back:{' '}
              {seconds(lat.total_ms.p50)} (slowest 1 in 20: {seconds(lat.total_ms.p95)}). About{' '}
              {seconds(lat.rerank_ms.p50)} of it is the re-ranker on the CPU. This and the model
              comparison were measured before the model also read the text around each match.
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
          verdict={`Adding keyword search (BM25) found ${hits(hybrid) - hits(vector)} more pages: within noise, but it gives the re-ranker better candidates.`}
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
          verdict={`Re-ranking the hybrid results raised it from ${hits(hybrid)} to ${hits(app)} of ${n}, the biggest step among these three.${reranked && notReranked ? ` On ${reranked.questions} public questions it made no clear difference (${reranked.found_top5} with it, ${notReranked.found_top5} without).` : ''}${lat ? ` It costs about ${seconds(lat.rerank_ms.p50)} per answer on a laptop CPU.` : ''}`}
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

        {plain && longer && (
          <Stage
            n={4}
            title="Show the model the text around each match"
            verdict={`Small passages are found well but often stop before the answer. With the passage before and after each match, the model answered ${longer.correct} of ${longer.questions} public questions correctly instead of ${plain.correct}.`}
            details={
              <>
                <p className="text-ink-soft">
                  The questions and answers come from a public data set about European Commission
                  reports, and are much harder than ours: many need several pages.{' '}
                  {choose && `${choose.answers[0]?.questions} other questions chose the setting; `}
                  the rule was written before the run.
                </p>
                {choose && (
                  <Bars
                    options={choose.answers.map((x) => ({
                      name: READS[x.id] ?? x.id,
                      hits: x.correct,
                      of: x.questions,
                      used: x.id === choose.winner,
                    }))}
                  />
                )}
                {results.neighbours && (
                  <>
                    <h3 className="mt-5 text-sm font-semibold">Our own questions</h3>
                    <Bars
                      options={results.neighbours.runs
                        .filter(
                          (x) => x.neighbours === 0 || x.neighbours === results.neighbours?.used,
                        )
                        .map((x) => ({
                          name: `${x.questions === 'reworded' ? 'Reworded' : 'Test set'}, ${x.neighbours ? 'with the text around' : 'match only'}`,
                          hits: count(x.correctness, x.answerable),
                          of: x.answerable,
                          used: x.neighbours > 0,
                        }))}
                    />
                  </>
                )}
                <p className="mt-3 text-ink-soft">
                  No person marked these answers. Public questions: {final?.judge_model}, a larger
                  model from another family.
                  {results.neighbours &&
                    ` Our own: ${a.judge_model}, the smaller judge used above.`}{' '}
                  Run on {final?.where}.
                </p>
              </>
            }
          >
            <Bars
              options={[plain, longer].map((x) => ({
                name: READS[x.id] ?? x.id,
                hits: x.correct,
                of: x.questions,
                used: x === longer,
              }))}
            />
          </Stage>
        )}

        {b && (
          <Stage
            n={4 + step}
            title="Write the answer"
            verdict="Qwen 3.5 (4B, 4-bit) answered the most test questions correctly among the models that fit fully on the laptop GPU. The next best was within noise, and faster."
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
                  Speeds describe this laptop ({b.gpu}), not the models: from the GPU&apos;s idle
                  temperature, and after minutes of back-to-back questions, when it throttles.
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
            n={5 + step}
            title={'Know when to say "I couldn\'t find this"'}
            verdict={
              stoppedByThreshold
                ? `In this test, a score threshold stopped ${stoppedByThreshold} of the ${unanswerable.length} unanswerable questions before the model was asked, and the model refused the other ${refusedByModel}.`
                : `The model decides. It refused ${refusedRight} of the ${a.unanswerable} questions the documents do not answer, and ${refusedWrong} of the ${a.answerable} they do. The bars show a limit on the search score, which we tried and dropped.`
            }
            details={
              <p className="text-ink-soft">
                The app no longer uses the threshold: it also refused 41 of the 63 reworded
                questions, so now the model decides. The bars and the{' '}
                {count(used[1].cross_validated.correct_refusal, a.unanswerable)} of {a.unanswerable}{' '}
                unanswerable questions the threshold alone refused come from 5-fold
                cross-validation: it is chosen on four fifths of the questions and tested on the
                rest.
              </p>
            }
          >
            <Bars
              options={thresholds.map(([name, v]) => ({
                name: `${name.includes('MiniLM') ? 'Small' : 'Larger'} re-ranker: answerable refused by mistake`,
                hits: count(v.cross_validated.false_refusal, a.answerable),
                of: a.answerable,
                used: stoppedByThreshold > 0 && name === app.reranker,
              }))}
            />
          </Stage>
        )}

        {extra && (
          <Stage
            n={6 + step}
            title="More comparisons"
            verdict={extraVerdict}
            details={
              <>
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
                      The same questions, reworded the way a newcomer would ask (written by an AI
                      agent)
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
                <p className="mt-3 text-ink-soft">
                  Quality only, run on {extra.where}.
                  {reworded && ' The rule for reading the reworded run was written before it.'}
                </p>
              </>
            }
          />
        )}

        {images && (
          <Stage
            n={(extra ? 7 : 6) + step}
            title="Images as documents"
            verdict={`The local vision model described ${images.images} pages with tables, turned into images, and their descriptions were searched like any other passage.`}
            details={
              <p className="text-ink-soft">
                With so few images to choose from this is an easy test: it shows the descriptions
                carry the tables&apos; text, not that image search matches text search. Run on{' '}
                {images.where}; not part of the {n}-question results.
              </p>
            }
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
    </div>
  )
}
