# Decisions

Each entry: the context, the options considered, the choice, and the evidence. Numbers come
from the reports in [`api/reports/`](../api/reports); see [evaluation.md](evaluation.md) for
how they were measured.

## Chunking strategy and size

**Context.** Chunks are the unit of retrieval and citation; too small loses context, too large
dilutes the embedding and the citation.

**Options.** Fixed-size character windows (400 / 800 / 1200 characters with overlap) or
semantic chunks (split where neighbouring sentences' embeddings diverge, 200 to 1200 characters).

**Choice.** <!-- decision:chunking -->

**Evidence.** <!-- evidence:chunking -->

## Hybrid search, and which reranker

**Context.** Embeddings capture meaning but miss exact terms (section numbers, codes such as
`--globals-only`, dollar limits); BM25 does the opposite.

**Options.** Vector search only; BM25 + vector fused with Reciprocal Rank Fusion (no score
calibration needed, k = 60); the fused list reranked by a cross-encoder, either
`cross-encoder/ms-marco-MiniLM-L-6-v2` (22M parameters) or `BAAI/bge-reranker-base` (278M).

**Choice.** <!-- decision:reranker -->

**Evidence.** <!-- evidence:reranker -->

The reranker runs on the CPU: a CUDA build of PyTorch would add about 2.5 GB to the install
and compete with the chat model for the 6 GB of VRAM.

## Refusal threshold

**Context.** A small model asked about something the documents do not cover tends to answer
anyway. The prompt asks it to refuse, but a check before the model is called is cheaper and
more reliable.

**Options.** Prompt only; a threshold on the best rerank score (cross-encoder scores are
comparable across questions, unlike RRF scores).

**Choice.** <!-- decision:threshold -->

**Evidence.** <!-- evidence:threshold -->

## Default chat model

**Context.** Three small model families fit a 6 GB GPU: Qwen 3.5 (4B), Ministral 3 (3B) and
Llama 3.2 (3B), each at 4-bit (Q4_K_M) and 8-bit (Q8_0).

**Choice.** <!-- decision:model -->

**Evidence.** <!-- evidence:model -->

Model tags pulled from the Ollama library (December 2026): `qwen3.5:4b-q4_K_M`,
`qwen3.5:4b-q8_0`, `ministral-3:3b-instruct-2512-q4_K_M`, `ministral-3:3b-instruct-2512-q8_0`,
`llama3.2:3b-instruct-q4_K_M`, `llama3.2:3b-instruct-q8_0`, plus `nomic-embed-text`. About
21 GB in total, slightly over the 20 GB budget, because the newest small Qwen and Ministral
builds include a vision projector. `qwen3.5:4b-q4_K_M` also serves as the vision model, so no
separate vision download is needed. Qwen 3.5 is a reasoning model; the client sends
`think: false` for any model that reports the `thinking` capability, so hidden reasoning does
not delay the first visible token.

## Judge model

**Context.** Faithfulness and correctness need a grader; no cloud judge is allowed.

**Choice.** `qwen3.5:4b-q8_0` with temperature 0, a fixed rubric and JSON-schema output
(`faithful`, `correct`, `reason`).

**Evidence.** The judge is validated against 30 hand-labelled answers rather than trusted; see
the agreement figure in [evaluation.md](evaluation.md). It is the 8-bit build of the same family
as the default answer model, which can favour that family's style; the hand labels are the
check on that.

## Why SSE rather than WebSockets

Answers stream one way, server to browser, and end. Server-Sent Events are plain HTTP: FastAPI
returns a `StreamingResponse`, proxies and the browser's network tools understand it, and there
is no connection state to manage. WebSockets would add a bidirectional protocol, reconnection
logic and a second code path for errors without any benefit here. The one wrinkle is that
`EventSource` only does GET, so the browser reads the stream from `fetch` with a small parser
(`web/src/api/sse.ts`, covered by tests).

## Why no LangChain or LlamaIndex

Each step is a few dozen lines of plain Python: page extraction, chunking, an embedding call,
BM25, RRF, a cross-encoder call, a prompt and a regex for citations. Writing them directly
keeps every step visible and testable with fakes, keeps the dependency tree small, and makes
the evaluation measure this code rather than a framework's defaults. The cost is writing the
Ollama client and the retrieval glue by hand: `app/rag/` is about 590 non-blank lines,
including both chunkers and the Ollama client.

## Why SQLite plus ChromaDB rather than one database

SQLite holds the relational data (sessions, messages, documents, chunk text, per-chat scope)
with foreign keys and cascading deletes. ChromaDB holds the vectors with `document_id`
metadata, so scope filtering happens inside the nearest-neighbour search. Both are embedded
files, so there is no server to run. One store would mean either vectors in SQLite (brute-force
search or an extension) or relational data in Chroma (no transactions, no cascades). The price
is keeping two stores in step: the same chunk id is used in both, deleting a document deletes
from both and rebuilds BM25, and the retriever ignores any vector whose chunk row is gone.

## Telemetry and privacy

Chroma's anonymized telemetry and the Hugging Face hub telemetry are switched off in
`app/__init__.py`. The only network access is the one-time download of the reranker and
Whisper weights; after that the app works offline. The API binds to localhost, and
state-changing requests need an `X-PrivateRAG` header so other websites cannot post to it.
