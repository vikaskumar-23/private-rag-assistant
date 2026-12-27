import { render, screen, within } from '@testing-library/react'
import type { Results } from '../api'
import fixture from './experiments.fixture.json'
import { ExperimentsView } from './ExperimentsPage'

const results = { ...(fixture as unknown as Results), extra_comparisons: null, images: null }

test('the overall answers come first, with counts', () => {
  render(<ExperimentsView results={results} />)
  const overall = screen.getByRole('region', { name: 'Overall' })
  expect(within(overall).getByText('52 of 63 answerable questions')).toBeInTheDocument()
  expect(within(overall).getByText('15 of 15')).toBeInTheDocument()
  expect(within(overall).getByText('8 of 63')).toBeInTheDocument()
})

test('a two-question gap is called noise, and re-ranking is compared with hybrid only', () => {
  render(<ExperimentsView results={results} />)
  expect(
    screen.getByText(/Semantic chunking did not help \(51 against 53 of 63\)/),
  ).toBeInTheDocument()
  expect(
    screen.getByText(/Re-ranking the hybrid results raised it from 55 to 60/),
  ).toBeInTheDocument()
  expect(screen.queryByText(/clear gain|clear winner/)).not.toBeInTheDocument()
})

test('it says which layer refused the unanswerable questions', () => {
  render(<ExperimentsView results={results} />)
  expect(
    screen.getByText(
      /threshold stopped 11 of the 15 unanswerable questions.*the model refused the other 4/,
    ),
  ).toBeInTheDocument()
})

test('the judge is not called validated, and latency is labelled by device', () => {
  render(<ExperimentsView results={results} />)
  expect(screen.getAllByText(/has not been checked yet/).length).toBeGreaterThan(0)
  expect(screen.getByText(/7\.3 s/)).toBeInTheDocument()
  expect(screen.getByText(/CPU only: 20\.7 s/)).toBeInTheDocument()
})

test('comparisons that are not measured are not shown', () => {
  render(<ExperimentsView results={results} />)
  expect(screen.queryByText(/not measured/i)).not.toBeInTheDocument()
  expect(screen.queryByText(/Keywords only/)).not.toBeInTheDocument()
})

test('extra comparisons appear, labelled with where they ran', () => {
  render(
    <ExperimentsView
      results={{
        ...results,
        extra_comparisons: {
          generated_at: '2026-12-25T00:00:00Z',
          where: 'an NVIDIA DGX A100 at my college',
          questions: 63,
          variants: [
            {
              id: 'app',
              name: 'Fixed chunks + hybrid + re-rank (the app)',
              hits_at_5: 60,
              hit_at_5: 0.952,
              mrr: 0.77,
              chunks: 2589,
            },
            {
              id: 'keyword',
              name: 'Keywords only (BM25)',
              hits_at_5: 50,
              hit_at_5: 0.794,
              mrr: 0.6,
              chunks: 2589,
            },
          ],
        },
      }}
    />,
  )
  expect(screen.getByText('Keywords only (BM25)')).toBeInTheDocument()
  expect(screen.getAllByText(/too close to call/).length).toBeGreaterThan(0)
  expect(screen.getByText(/DGX A100 at my college/)).toBeInTheDocument()
})

test('the reworded questions are shown next to the original ones', () => {
  const variants = [
    { id: 'app', name: 'The app', hits_at_5: 47, hit_at_5: 0.746, mrr: 0.47, chunks: 2589 },
    {
      id: 'keyword',
      name: 'Keywords only (BM25)',
      hits_at_5: 27,
      hit_at_5: 0.43,
      mrr: 0.26,
      chunks: 2589,
    },
  ]
  const report = { generated_at: '', where: 'a college server', questions: 63, variants }
  const original = variants.map((v, i) => ({ ...v, hits_at_5: [60, 59][i]! }))
  render(
    <ExperimentsView
      results={{
        ...results,
        extra_comparisons: { ...report, variants: original },
        extra_reworded: report,
      }}
    />,
  )
  expect(screen.getByText(/keywords alone fell to 27 and the app found 47/)).toBeInTheDocument()
  expect(
    screen.getByRole('heading', { name: /reworded the way a newcomer would ask/ }),
  ).toBeInTheDocument()
})

test('labels from a second AI are never called a person check', () => {
  const agreement = { n: 30, faithful: 28 / 30, correct: 29 / 30, overall: 0.9 }
  const labelled = {
    ...results,
    answers: {
      ...results.answers!,
      judge_agreement: { ...agreement, labelled_by: 'second_ai' as const },
    },
  }
  render(<ExperimentsView results={labelled} />)
  expect(screen.getByText(/marked by a local AI judge, not a person/)).toBeInTheDocument()
  expect(
    screen.getByText(/A second AI agreed on 27 of 30 of its marks, no person/),
  ).toBeInTheDocument()
  expect(screen.queryByText(/labelled by a person/)).not.toBeInTheDocument()
})

test('longer passages: the final public questions are shown, the choosing ones in the details', () => {
  const report = { where: 'a college server', judge_model: 'gemma4:31b', winner: 'app-near1' }
  const row = (id: string, questions: number, correct: number) => ({
    id,
    questions,
    correct,
    mean_chars: 2000,
  })
  const search = [
    { id: 'app', questions: 200, found_top5: 158 },
    { id: 'hybrid', questions: 200, found_top5: 165 },
  ]
  const answers = {
    ...results.answers!,
    items: results.answers!.items!.map((i) => ({ ...i, refused_before_model: false })),
  }
  render(
    <ExperimentsView
      results={{
        ...results,
        answers,
        hr_choose: {
          ...report,
          search: [],
          answers: [row('app', 118, 25), row('app-near1', 118, 36)],
        },
        hr_report: { ...report, search, answers: [row('app', 200, 56), row('app-near1', 200, 73)] },
        neighbours: {
          used: 1,
          runs: [{ questions: 'reworded', neighbours: 1, answerable: 63, correctness: 46 / 63 }],
        },
      }}
    />,
  )
  expect(
    screen.getByText(/answered 73 of 200 public questions correctly instead of 56/),
  ).toBeVisible()
  expect(screen.getByText(/no clear difference \(158 with it, 165 without\)/)).toBeVisible()
  expect(screen.getByText(/36 of 118/)).toBeInTheDocument()
  expect(
    screen.getByText(/Public questions: gemma4:31b.*Our own: qwen3.5:4b-q8_0/),
  ).toBeInTheDocument()
  expect(screen.getByText(/The model decides\. It refused 15 of the 15/)).toBeInTheDocument()
  expect(screen.queryByText(/came from the score/)).not.toBeInTheDocument()
})
