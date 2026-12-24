import { render, screen } from '@testing-library/react'
import type { BenchmarkReport, BurstReport } from '../../api'
import { ModelsCard } from './ModelsCard'

const report: BenchmarkReport = {
  generated_at: '2026-12-24T07:53:16+00:00',
  gpu: 'RTX 3060 Laptop GPU',
  prompts: 30,
  runs: 3,
  max_tokens: 256,
  models: [
    {
      tag: 'qwen3.5:4b-q4_K_M',
      family: 'qwen3.5',
      parameters: '4B',
      quantization: 'Q4_K_M',
      size_gb: 3.4,
      tokens_per_s: 16.8,
      ttft_ms_p50: 180,
      ttft_ms_p95: 1548,
      total_ms_p50: 5000,
      vram_gb: 3.35,
      gpu_share: 1,
      faithfulness: 0.926,
      correctness: 0.8,
    },
  ],
}

const burst: BurstReport = {
  generated_at: '2026-12-24T12:00:00+00:00',
  prompts: 5,
  models: [
    {
      tag: 'qwen3.5:4b-q4_K_M',
      tokens_per_s: 55.4,
      gpu_before: { gpu_temperature_c: 55, gpu_sm_clock_mhz: 210 },
      gpu_after: { gpu_temperature_c: 84, gpu_sm_clock_mhz: 1500 },
    },
  ],
}

test('speeds are labelled as sustained, and as properties of this laptop', () => {
  render(<ModelsCard report={report} chosen={null} />)
  expect(screen.getByRole('columnheader', { name: /sustained tok\/s/i })).toBeInTheDocument()
  expect(screen.getByText(/describe this laptop/i)).toBeInTheDocument()
})

test('a cool-start column appears next to the sustained speed when measured', () => {
  render(<ModelsCard report={report} chosen={null} burst={burst} />)
  expect(screen.getByRole('columnheader', { name: /cool start tok\/s/i })).toBeInTheDocument()
  expect(screen.getByRole('cell', { name: '55.4' })).toBeInTheDocument()
})
