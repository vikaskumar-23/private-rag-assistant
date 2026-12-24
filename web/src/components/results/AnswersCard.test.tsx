import { render, screen } from '@testing-library/react'
import type { AnswersReport } from '../../api'
import { AnswersCard } from './AnswersCard'

const report: AnswersReport = {
  generated_at: '2026-12-23T21:19:54+00:00',
  git_commit: 'abc1234',
  model: 'qwen3.5:4b-q4_K_M',
  judge_model: 'qwen3.5:4b-q8_0',
  pipeline: {
    chunking: 'fixed',
    mode: 'hybrid',
    reranker: 'bge',
    refusal_threshold: 0.59,
    top_k: 5,
  },
  questions: 78,
  answerable: 63,
  unanswerable: 15,
  faithfulness: 0.945,
  correctness: 0.825,
  correct_refusal: 1,
  false_refusal: 0.127,
  latency_ms: { p50: 20700, p95: 29800 },
  judge_agreement: null,
}

test('without human labels the card says the judge is not validated', () => {
  render(<AnswersCard report={report} />)
  expect(screen.getByText(/not been checked against human labels yet/i)).toBeInTheDocument()
  expect(screen.queryByText(/were checked against/i)).not.toBeInTheDocument()
})

test('with human labels the card reports the check', () => {
  render(
    <AnswersCard
      report={{ ...report, judge_agreement: { n: 30, faithful: 0.9, correct: 0.85, overall: 0.8 } }}
    />,
  )
  expect(screen.getByText(/checked against 30 answers labelled by a person/i)).toBeInTheDocument()
})
