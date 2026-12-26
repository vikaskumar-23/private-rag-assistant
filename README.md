# PrivateRAG

Ask questions about your own PDFs and images, by typing or speaking. Models on your own computer
write the answer, cite the page it came from, and say so when your documents don't contain it. Once
the models are downloaded, nothing is sent to the internet.

Its accuracy is measured: 78 test questions over 310 pages of public documents, four retrieval setups
and six local model builds compared on them, and a CI job that fails when retrieval quality drops.

| Try it | What it is |
|---|---|
| [Live copy](https://privaterag-app.vercel.app) | The real app on a **rented server: use sample or public files only**. Ask about three sample documents without an account, or sign in with Google or an email and password to add your own files. The GPU sleeps when idle; waking it takes about 35 s, then about 4 s for the answer. |
| [Showcase](https://privaterag-showcase.vercel.app) | A recording of the app on a laptop: pick a recorded question and see its answer. |
| [On your computer](#quick-start) | The fully private version. |

![A recorded answer in the showcase, with the cited page open beside it](docs/images/chat.png)

## What it does

- **Chat with your documents.** Add PDFs or images, click **Process documents**, and ask. Answers
  stream in with numbered citations; clicking one opens the cited page with the passage highlighted.
- **Refuses instead of guessing.** If the passages don't support an answer, the reply is "I couldn't
  find this in your documents." When the search result is clearly weak, the model is not even asked.
- **Images and voice.** Images among your documents are described by a local vision model and
  searched like text; an image attached to a question is answered from the image itself.
  faster-whisper turns a spoken question into text you can edit before sending.
- **Local models only.** Pick any chat model installed in Ollama. Chats are kept in SQLite and
  survive restarts.
- **Experiments page.** Every comparison below, read from the committed reports in
  [`api/reports/`](api/reports).

| Experiments | Sign-in on the live copy |
|---|---|
| ![The Experiments page: five headline numbers and the first comparisons](docs/images/experiments.png) | ![The sign-in dialog with Google's button and the note about the rented server](docs/images/sign-in.png) |

## Results

All numbers come from [`api/reports/`](api/reports), produced by the scripts in
[`api/evals/`](api/evals) and copied into these tables by `uv run python -m evals.render_results`.
Method and caveats: [docs/evaluation.md](docs/evaluation.md).

### Retrieval: 63 answerable questions, 6 PDFs, 310 pages

<!-- results:retrieval -->
| Setup | Hit@1 | Hit@5 | MRR | Median latency |
|---|---|---|---|---|
| 1. Fixed chunks + vector | 61.9% | 84.1% (53 of 63) | 0.714 | 1 ms |
| 2. Semantic chunks + vector | 55.6% | 81.0% (51 of 63) | 0.671 | 2 ms |
| 3. Best chunks + hybrid (BM25 + vector, RRF) | 63.5% | 87.3% (55 of 63) | 0.745 | 9 ms |
| **4. Setup 3 + cross-encoder rerank** (app default) | 65.1% | 95.2% (60 of 63) | 0.771 | 3994 ms |

Fixed chunks: 400 characters with 75 overlap, the best size in the sweep. A gap of one or two questions out of 63 is within noise.
<!-- /results:retrieval -->

### Answer quality: all 78 questions through the full app pipeline

A local model marks the answers. It is from the same family as the model it judges, and no person has
checked its marks; see [Limitations](#limitations). This run used the laptop CPU, so its times are CPU
times.

<!-- results:answers -->
| Metric | Value |
|---|---|
| Faithful to the passages (answered questions) | 94.5% |
| Correct (answerable questions, n = 63) | 82.5% |
| Correct refusals (unanswerable, n = 15) | 100.0% |
| Refused although answerable | 12.7% |
| Judge agreement with labels written blind to it | 27 of 30 (labels by a second AI model, not a person) |
| Time to full answer, p50 / p95 (CPU only) | 20.7 s / 29.8 s |

Answer model `qwen3.5:4b-q4_K_M`, judge `qwen3.5:4b-q8_0` (same model family as the answer model, so its verdicts may be generous). Of the 15 unanswerable questions, the score threshold stopped 11 before the model and the model refused 4 itself. Of the 8 answerable questions refused by mistake, 1 by the threshold and 7 by the model.
<!-- /results:answers -->

### End-to-end latency on the GPU

Measured by `evals/measure_latency.py`: every test question through the app's own path (retrieve,
rerank, threshold, then the chat model streaming the answer), after one warm-up question. The
questions run back to back, so this is the sustained case on a throttled laptop GPU; a single
question after a pause generates faster. About 3 s of the 7.3 s median is the cross-encoder
reranker on the CPU: the price of raising hit@5 from 87% to 95%. Running it on the GPU would need a
CUDA build of PyTorch (about 2.5 GB more) and VRAM that the chat model uses; a smaller reranker is
faster but gives more false refusals (see [docs/decisions.md](docs/decisions.md)).

<!-- results:latency -->
| Stage | p50 | p95 |
|---|---|---|
| Retrieve (embed, BM25, vector search, rerank) | 3.0 s | 6.1 s |
| of which rerank (CPU) | 3.0 s | 6.1 s |
| First word of the answer | 4.6 s | 8.8 s |
| Generation (streaming the answer) | 4.0 s | 8.8 s |
| Full answer | 7.3 s | 14.0 s |

The app's own path, on the GPU (NVIDIA GeForce RTX 3060 Laptop GPU (6144 MiB)): `qwen3.5:4b-q4_K_M`, reranker `BAAI/bge-reranker-base` on the CPU, up to 768 new tokens. 66 of 78 questions reached the model (the rest were refused by the threshold, which is faster). Before the run: 10% CPU in use, GPU at 80 C.
<!-- /results:latency -->

### Local models on an RTX 3060 Laptop GPU (6 GB)

`qwen3.5:4b-q4_K_M` is the default: the most correct 4-bit build that fits fully on the GPU. From
the GPU's idle temperature it generates about 74 tokens/s; asked back to back for minutes, the
laptop GPU throttles and it sustains about 17. Both speeds describe this laptop, not the model.

<!-- results:benchmark -->
| Model | Cool start tok/s | Sustained tok/s | First token p50 / p95 | GPU memory | On GPU | Faithful | Correct |
|---|---|---|---|---|---|---|---|
| `qwen3.5:4b-q4_K_M` | 73.5 | 16.8 | 180 / 1548 ms | 3.4 GB | 100.0% | 92.6% | 80.0% |
| `qwen3.5:4b-q8_0` | 26.0 | 12.9 | 1732 / 1972 ms | 3.7 GB | 63.4% | 96.2% | 83.3% |
| `ministral-3:3b-instruct-2512-q4_K_M` | 98.9 | 23.1 | 106 / 656 ms | 3.4 GB | 100.0% | 90.9% | 66.7% |
| `ministral-3:3b-instruct-2512-q8_0` | 35.5 | 18.5 | 139 / 1089 ms | 3.6 GB | 67.3% | 96.0% | 73.3% |
| `llama3.2:3b-instruct-q4_K_M` | 108.3 | 29.8 | 105 / 341 ms | 3.1 GB | 100.0% | 85.2% | 73.3% |
| `llama3.2:3b-instruct-q8_0` | 62.1 | 21.5 | 136 / 750 ms | 4.2 GB | 84.9% | 80.8% | 70.0% |

NVIDIA GeForce RTX 3060 Laptop GPU (6144 MiB); 30 prompts x 3 runs after one warm-up, up to 256 new tokens each. GPU temperature 79-80 C before each model and 91-93 C after the sustained runs (the laptop GPU throttles its clock under sustained load). Cool start: the first 5 prompts, starting at 72-78 C (the idle temperature; clock 997-1845 MHz at the end), about what one question gets after a pause. Sustained: all runs back to back, what a long session gets. Both describe this laptop, not the models.
<!-- /results:benchmark -->

## Architecture

```mermaid
flowchart LR
  UI["React app<br/>Chat with documents, Experiments"] -- "REST + SSE" --> API["FastAPI"]
  API --> RET["Retriever<br/>BM25 + vector, RRF, cross-encoder"]
  RET --> CH[("ChromaDB")]
  RET --> SQL[("SQLite")]
  API --> OLL["Ollama<br/>chat, vision, embeddings"]
  API --> ASR["faster-whisper"]
  API --> REP[("reports/*.json")]
```

A question goes through hybrid retrieval (vector and BM25 candidates fused with Reciprocal
Rank Fusion, then reranked by a cross-encoder), a refusal check on the best rerank score, and a
grounded prompt that asks the model to cite passage numbers. Chunks never cross a page, so
every citation maps to one page. Details: [docs/architecture.md](docs/architecture.md).

## Quick start

You need [Ollama](https://ollama.com) running on the host:

```bash
ollama pull nomic-embed-text
ollama pull qwen3.5:4b-q4_K_M
```

Then either run everything in containers:

```bash
docker compose up --build        # http://localhost:5181
```

or run the two parts in two terminals ([uv](https://docs.astral.sh/uv/) and Node.js 22):

```bash
cd api && uv sync && uv run uvicorn app.main:create_app --factory --port 8101
```

```bash
cd web && npm install && npm run dev          # http://localhost:5181
```

No GPU? Set `PRAG_NUM_GPU=0` and everything runs on the CPU, just slower. Setup, configuration
and tests: [docs/development.md](docs/development.md). HTTP API: [docs/api.md](docs/api.md)
or `http://localhost:8101/docs`.

Rerun the main evaluation: the four retrieval setups, the answers and the model benchmark, then the
tables (the benchmark alone takes a couple of hours). The other checks are separate scripts in
`api/evals/`, listed in [`reproduce.py`](api/evals/reproduce.py):

```bash
cd api && uv run python -m evals.reproduce
```

## Decisions

Each choice, the alternatives and the evidence are in [docs/decisions.md](docs/decisions.md).

## Limitations

- The test set is small (63 answerable questions; one question is about 1.6 points of hit@5)
  and was drafted by an AI agent and checked against the source pages by a second AI model, not by a
  person. One expected answer (q061) was corrected after that check; the app had refused q061, so no
  score changed. Treat a gap of one or two questions as noise.
- The answers above were measured with a rerank-score limit that refused before the model was asked. The app no longer uses
  it, because it refused 41 of 63 reworded questions ([why](docs/decisions.md#refusal-threshold)). Without it the app answers more
  everyday questions and is wrong more often.
- The chunking, search mode, reranker and that limit were all chosen on the same 63 answerable
  questions they are reported on, so the final numbers are optimistic. Cross-validating the pick
  among the four setups gives the same hit@5 (0.952), because the reranked setup wins on every fold;
  chunk size and reranker were not cross-validated. For the
  threshold, the cross-validated rates in [docs/evaluation.md](docs/evaluation.md) are the honest estimate.
- Scanned PDFs without a text layer are processed without text (no OCR), so nothing in them is found.
  Add the pages as images instead.
- Follow-up questions are retrieved on their own text, so "and during probation?" retrieves
  worse than a self-contained question.
- A question with an attached image goes to the vision model without searching documents.
- The judge (`qwen3.5:4b-q8_0`) is from the same family as the model it judges (`qwen3.5:4b-q4_K_M`),
  which is a real weakness. A second AI model marked the first 30 of the 55 answers without seeing the
  judge's verdicts; they agreed on 27. Twice (q011, q035) the judge passed an unsupported extra claim
  that the second AI caught, so 95% faithful is probably a little high. No person has checked these
  marks.
- The model sometimes refuses even when the right passage was retrieved (5 of the 8 false refusals);
  the strict refusal instruction makes a 4B model over-cautious.
- Speeds and latencies describe this laptop: under sustained load its GPU reaches about 90 C and
  drops to its 210 MHz clock floor, so sustained figures are well below a cool start. Each report
  records the GPU temperature and clock.

## Project layout

```
api/            FastAPI app (app/), live copy (hosted/), evaluation (evals/), tests, config.yaml, reports/
web/            React + Vite + TypeScript + Tailwind frontend
docs/           architecture, decisions, evaluation, development, API
docker-compose.yml
```

## License

[MIT](LICENSE) © 2026 Vikas Kumar
