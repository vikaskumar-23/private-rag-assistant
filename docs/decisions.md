# Decisions

Each entry: the context, the options considered, the choice, and the evidence. Numbers come
from the reports in [`api/reports/`](../api/reports); see [evaluation.md](evaluation.md) for
how they were measured.

## Chunking strategy and size

**Context.** Chunks are the unit of retrieval and citation; too small loses context, too large
dilutes the embedding and the citation.

**Options.** Fixed-size character windows (400 / 800 / 1200 characters with overlap) or
semantic chunks (split where neighbouring sentences' embeddings diverge, 200 to 1200 characters).

**Choice.** Fixed-size chunks of 400 characters with 75 characters of overlap.

**Evidence.** With vector search only (`reports/retrieval.json`, commit `5b0710f`), 400-character chunks found the right page in the top five for 53 of 63 questions (84.1%, MRR 0.714), 800 for 51 (81.0%, MRR 0.619) and 1200 for 53 (84.1%, MRR 0.681). Semantic chunks found 51 of 63 (81.0%, MRR 0.671). Gaps of one or two questions out of 63 are within noise, so semantic chunking did not help and we kept the simpler fixed chunks; 400 was chosen for its higher MRR. Many answers here are short facts and table values, which small chunks keep in focus.

## Hybrid search, and which reranker

**Context.** Embeddings capture meaning but miss exact terms (section numbers, codes such as
`--globals-only`, dollar limits); BM25 does the opposite.

**Options.** Vector search only; BM25 + vector fused with Reciprocal Rank Fusion (no score
calibration needed, k = 60); the fused list reranked by a cross-encoder, either
`cross-encoder/ms-marco-MiniLM-L-6-v2` (22M parameters) or `BAAI/bge-reranker-base` (278M).

**Choice.** Hybrid search (BM25 + vector, RRF) reranked by `BAAI/bge-reranker-base`.

**Evidence.** On fixed 400-character chunks, hybrid search raised hit@5 from 84.1% to 87.3% and MRR from 0.714 to 0.745. Reranking with bge-reranker-base raised hit@5 to 95.2% (MRR 0.771); MiniLM reached 88.9% hit@5 with a slightly higher MRR (0.784). The model sees the top five passages, so hit@5 matters most, and bge's scores also give far fewer false refusals (next decision). The cost is latency: in the app's own path on a quiet machine (`reports/latency.json`), the bge reranker takes 3.0 s of the 7.3 s median answer on the laptop CPU. (The 4.1 s versus 0.65 s for MiniLM in `reports/retrieval.json` were measured while other jobs loaded the CPU; compare them only with each other.)

**Checked with reworded questions.** In the extra run on a college server (`reports/extra_comparisons.json`), keyword
search alone found the right page for 59 of 63 questions against the app's 60: too close to call, with
a higher MRR (0.787 against 0.771) and none of the re-ranker's cost. Re-ranking's gain (55 to 60) is
over hybrid search without re-ranking, not over keywords alone. One possible reason is that the test
questions reuse the documents' own words, which suits keyword search; that is not established. A
second run with reworded questions tested it, with the reading rule fixed beforehand (see
docs/evaluation.md): keywords alone fell to 27 of 63 while the app's setup found 47, so hybrid search
with re-ranking stays. Meaning search with re-ranking but no keywords also found 47 there, so the
keyword half earns its place on exact-term questions, not on reworded ones. The reworded set was
written by an AI agent; 47 of 63 is the fairer number for people who ask in their own words.

**Caveat.** The chunk size, search mode, reranker and refusal threshold were all chosen on the same
63 questions they are measured on, so these numbers are optimistic. Cross-validating only the pick
among the four setups (`reports/selection_cv.json`) still gives hit@5 95.2%, because the reranked
setup wins on every fold; a fresh question set would likely score lower.

The reranker runs on the CPU: a CUDA build of PyTorch would add about 2.5 GB to the install
and compete with the chat model for the 6 GB of VRAM.

## How much text the model reads around a match

**Context.** Chunks of 400 characters are found well, but a table or an explanation is often cut in half, and the model then
says that it cannot find the answer.

**Options.** The matching chunks only; one or two neighbouring chunks on each side, from the same page; larger chunks (800 or
1,200 characters).

**Choice.** One chunk before and after each match (`retrieval.neighbours: 1`). The search still uses the small chunks, and a
citation still names one page.

**Evidence.** On 118 questions of a public data set the app answered 25 correctly with the matching chunks only, 36 with one
neighbour, 38 with two and 38 with chunks of 1,200 characters. The rule written before the run counts a gap of 2 as equal and
takes the setting with the least text. On 200 other questions it was 73 against 56 (sign test, p = 0.0015). Details:
[evaluation](evaluation.md#a-public-question-set-rules-fixed-before-the-run).

**Price.** About twice as much text for the model to read per question. Chunks of 1,200 characters would also have worked, but
every stored document would have to be processed again.

**The same data on re-ranking.** On these public questions the re-ranker did not find the right page more often than hybrid search
without it (158 against 165 of 200, could be chance). It stays because of its gain on the project's own questions, and is
the first thing to test again with other documents.

## Refusal threshold

**Context.** A small model asked about something the documents do not cover tends to answer
anyway. The prompt asks it to refuse, but a check before the model is called is cheaper and
more reliable.

**Options.** Prompt only; a threshold on the best rerank score (cross-encoder scores are
comparable across questions, unlike RRF scores).

**Choice.** Prompt only: the model decides (`retrieval.refusal_threshold: null`). Until 27 December 2026 the app also
refused before calling the model when the best bge rerank score was below 0.5925.

**Why it changed.** The limit was tuned on questions that use the documents' own words. A user asked "what was the best map
0.5 score we were able to achieve?" about a report that answers it, and was refused. On the 63 reworded questions the limit
stopped 41, and in 28 of those 41 the right page was already among the five passages. With the limit off, the model answered
28 of the 41: 19 right, 3 partly right and 6 wrong (marked by an AI model, not by a person), and declined the other 13. Of the
11 unanswerable test questions the limit used to stop, the model declined 10 with the fixed sentence and answered the
other by saying that the documents do not give the number. The price: 6 wrong answers that used to be refusals, and a model
call for every off-topic question.

**How the old limit was chosen.** By maximising balanced accuracy on the 15 unanswerable and 63 answerable questions (`reports/threshold.json`). Held-out (5-fold) rates: 66.7% correct refusals and 6.3% false refusals for bge, versus 73.3% and 19.0% for MiniLM's best threshold. A threshold only applies to the reranker it was tuned for, because score scales differ.

## Default chat model

**Context.** Three small model families fit a 6 GB GPU: Qwen 3.5 (4B), Ministral 3 (3B) and
Llama 3.2 (3B), each at 4-bit (Q4_K_M) and 8-bit (Q8_0).

**Choice.** `qwen3.5:4b-q4_K_M` (also the vision model).

**Evidence.** From `reports/benchmark.json` (30 prompts x 3 runs, RTX 3060 Laptop GPU): among the 4-bit
builds it answered the most questions correctly (80.0%, against 73.3% for Llama 3.2 3B and 66.7%
for Ministral 3 3B), fits entirely on the GPU (3.4 GB) and generates 73.5 tokens/s from the GPU's idle temperature, 16.8
sustained once the laptop GPU throttles (`reports/burst.json`, `reports/benchmark.json`). Llama 3.2 3B
is faster (108.3 cool start, 29.8 sustained), so it is the choice when speed matters more than accuracy. The
8-bit Qwen build was slightly more correct (83.3%) but did not fit in the free VRAM (63% of it on the
GPU), which raised its median time to first token from 0.18 s to 1.7 s. Speeds were re-measured on a
quiet machine; the ranking did not change, so neither did the choice. Caveat: the judge is also a
Qwen 3.5 model and may favour Qwen answers, and no person has checked its marks.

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

**Evidence.** A second AI model, not a person, marked 60 of its answers without seeing the verdicts;
they agreed on 48 (`evals/judge_labels_second_ai.jsonl`). The judge is the 8-bit build of the same
family as the default answer model, which can favour that family's style. A person's marks can be
added with `evals/label_answers.py` and then take precedence.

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
Ollama client and the retrieval glue directly: `app/rag/` is about 590 non-blank lines,
including both chunkers and the Ollama client.

## Why SQLite plus ChromaDB rather than one database

SQLite holds the relational data (sessions, messages, documents, chunk text, per-chat scope)
with foreign keys and cascading deletes. ChromaDB holds the vectors with `document_id`
metadata, so scope filtering happens inside the nearest-neighbour search. Both are embedded
files, so there is no server to run. One store would mean either vectors in SQLite (brute-force
search or an extension) or relational data in Chroma (no transactions, no cascades). The price
is keeping two stores in step: the same chunk id is used in both, deleting a document deletes
from both and rebuilds BM25, and the retriever ignores any vector whose chunk row is gone.

## Sign in with Google on the hosted demo

**Context.** The hosted demo has password accounts without an email check. Visitors wanted a way in
without one more password. The version on your own computer has no accounts and stays offline.

**Choice.** Google's own button gives the browser an ID token; the API checks it with Google's library
(signature, audience, issuer, expiry, verified email) and then starts the same session as a password
login. One route both signs in and signs up.

- An account is found by Google's id for the person (`sub`), never by the email alone. Because nobody
  checks the email of a password account, one with the same email is linked only after its password.
- A stranger may have signed up with the email first. If Google runs the mailbox (Gmail or Workspace),
  its owner can remove that password instead: its sessions end, the files and chats stay. For any other
  address Google checked the email only once, so the password is still needed.
- A Google-only account is deleted with a new Google token (at most 5 minutes old) for the same id, as
  others are with their password: a session alone never deletes.
- Two first sign-ins of one person at the same moment (a double click, two tabs) make one account: the
  request that comes second finds the new account and signs in to it.
- `users.google_sub` is added at start-up with `ALTER TABLE`, and `password_hash` stays `NOT NULL`
  with an empty value for Google-only accounts, so no table is rebuilt and no live row rewritten.

**Cost.** One dependency (`google-auth`, hosted demo only), and the hosted page loads a script from
Google when the sign-in dialog opens. A lost Google account cannot be recovered here either.

## Shares of the hosted demo's daily limits

**Context.** The backend's address is public, so a caller can skip the website and send any
`X-Forwarded-For` they like. Limits per address then stop nobody: one caller could use every question
and GPU minute of the day.

**Choice.** Limits that do not depend on what the caller claims stand next to the ones per address: a
share for all visitors without an account together, and one per connecting address. The GPU starts only
for a caller who may still ask something. The rest of the day is left for people with accounts.

**Cost.** On a busy day visitors reach their share before the server's limit, and are asked to sign in.
One person can still take the visitors' share for a day, and someone with many real addresses can
make several accounts; the daily GPU cap and the monthly spending limit bound what that costs.

**Measured on the hosted demo (27 Dec 2026).** Through the website, made-up address headers are ignored:
the limits per address count the visitor's real address, and the connecting address is one of a few of
Vercel's (3 different ones in about 80 requests). Sent directly to the backend, a made-up
`X-Forwarded-For` is replaced by Modal (17 of 17), but a made-up `X-Vercel-Forwarded-For` counted as a
new address every time (8 of 8). The connecting address stayed the caller's real one, so the two shares
still count against it: such a caller gets at most 60% of the day's questions without an account and 80% in all. Exact
limits per address would need a secret header that Vercel adds and the backend checks.

## Telemetry and privacy

Chroma's anonymized telemetry and the Hugging Face hub telemetry are switched off in
`app/__init__.py`. On your own computer the only network access is the one-time download of the reranker and
Whisper weights; after that the app works offline. The API binds to localhost, and
state-changing requests need an `X-PrivateRAG` header so other websites cannot post to it. It also
answers only to the names `localhost` and `127.0.0.1`, so a website that points its own name at your
computer ("DNS rebinding") is refused.
