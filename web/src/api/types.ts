// Mirrors the FastAPI schemas in api/app/schemas.py and the reports written by api/evals.

export type Role = 'user' | 'assistant'
export type MessageKind = 'text' | 'image' | 'voice'
export type ChatMode = 'chat' | 'rag' | 'vision'
export type DocumentStatus = 'processing' | 'ready' | 'failed'

export interface Health {
  status: 'ok'
  ollama: boolean
}

export interface ModelInfo {
  name: string
  parameter_size: string | null
  quantization: string | null
  size_bytes: number
  vision: boolean
  /** The chat model set in config.yaml. */
  default: boolean
}

export interface Session {
  id: string
  title: string
  created_at: string
}

export interface Citation {
  n: number
  document_id: string
  filename: string
  page: number
  chunk_id: string
  text: string
}

export interface Message {
  id: number
  session_id: string
  role: Role
  kind: MessageKind
  content: string
  attachment_path: string | null
  citations: Citation[] | null
  created_at: string
}

export interface DocumentInfo {
  id: string
  filename: string
  pages: number | null
  chunks: number
  status: DocumentStatus
  created_at: string
}

export interface PageText {
  document_id: string
  filename: string
  page: number
  pages: number
  text: string
}

export interface Transcript {
  text: string
  language: string
  duration_s: number
}

export type ChatEvent =
  | { event: 'meta'; data: { user_message_id: number; model: string } }
  | { event: 'token'; data: { t: string } }
  | {
      event: 'done'
      data: { message_id: number; citations: Citation[]; refused: boolean; mode: ChatMode }
    }
  | { event: 'error'; data: { detail: string } }

export interface SendMessageInput {
  sessionId: string
  content: string
  kind: 'text' | 'voice'
  model?: string
  image?: File
}

export interface TypeScore {
  n: number
  hit_at_5: number
  mrr: number
}

export interface RetrievalSetup {
  id: number
  name: string
  chunking: 'fixed' | 'semantic'
  mode: 'vector' | 'hybrid'
  reranker: string | null
  chunks: number
  hit_at_1: number
  hit_at_5: number
  mrr: number
  latency_ms_p50: number
  by_type: Record<string, TypeScore>
}

export interface RetrievalReport {
  generated_at: string
  git_commit: string | null
  embed_model: string
  corpus: { documents: number; pages: number }
  questions: number
  depth: number
  best_chunking: string
  default_setup: number
  setups: RetrievalSetup[]
  reranker_ablation: {
    model: string
    hit_at_1: number
    hit_at_5: number
    mrr: number
    latency_ms_p50: number
  }[]
  chunk_size_sweep: {
    size: number
    overlap: number
    chunks: number
    hit_at_5: number
    mrr: number
  }[]
}

export interface ThresholdReport {
  generated_at: string
  reranker: string
  answerable: number
  unanswerable: number
  chosen: {
    threshold: number
    correct_refusal: number
    false_refusal: number
    balanced_accuracy: number
  }
  cross_validated: { folds: number; correct_refusal: number; false_refusal: number }
}

export interface AnswersReport {
  generated_at: string
  git_commit: string | null
  model: string
  judge_model: string
  pipeline: {
    chunking: string
    mode: string
    reranker: string | null
    refusal_threshold: number | null
    top_k: number
  }
  questions: number
  answerable: number
  unanswerable: number
  faithfulness: number
  correctness: number
  correct_refusal: number
  false_refusal: number
  latency_ms: { p50: number; p95: number }
  device?: string
  judge_agreement: { n: number; faithful: number; correct: number; overall: number } | null
}

export interface BenchmarkModel {
  tag: string
  family: string
  parameters: string
  quantization: string
  size_gb: number
  tokens_per_s: number
  ttft_ms_p50: number
  ttft_ms_p95: number
  total_ms_p50: number
  vram_gb: number
  gpu_share: number
  faithfulness: number
  correctness: number
}

export interface BenchmarkReport {
  generated_at: string
  gpu: string
  prompts: number
  runs: number
  max_tokens: number
  models: BenchmarkModel[]
}

export interface Percentiles {
  p50: number
  p95: number
}

export interface LatencyReport {
  generated_at: string
  git_commit: string | null
  device: string
  gpu: string
  model: string
  questions: number
  reached_model: number
  retrieve_ms: Percentiles
  rerank_ms: Percentiles
  first_token_ms: Percentiles
  generation_ms: Percentiles
  total_ms: Percentiles
}

export interface GpuState {
  gpu_temperature_c: number | null
  gpu_sm_clock_mhz: number | null
}

export interface BurstReport {
  generated_at: string
  prompts: number
  models: { tag: string; tokens_per_s: number; gpu_before: GpuState; gpu_after: GpuState }[]
}

export interface Results {
  retrieval: RetrievalReport | null
  threshold: ThresholdReport | null
  answers: AnswersReport | null
  benchmark: BenchmarkReport | null
  latency: LatencyReport | null
  burst: BurstReport | null
}
