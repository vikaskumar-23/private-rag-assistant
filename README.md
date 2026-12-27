# PrivateRAG

Ask questions about your own PDFs and images, by typing or speaking. Models on your own computer
write the answer, cite the page it came from, and say so when your documents don't contain it. Once
the models are downloaded, nothing is sent to the internet.

Its accuracy is measured: 78 own test questions over 310 pages, 318 questions of a public data set over
1,110 pages, four retrieval setups and six local model builds compared, and a CI job that fails when
retrieval quality drops.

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
  find this in your documents."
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
checked its marks; see [Limitations](#limitations).

<!-- results:answers -->
| Metric | Value |
|---|---|
| Faithful to the passages (answered questions) | 98.3% |
| Correct (answerable questions, n = 63) | 90.5% |
| Correct refusals (unanswerable, n = 15) | 100.0% |
| Refused although answerable | 4.8% |
| Judge agreement with labels written blind to it | 48 of 60 (labels by a second AI model, not a person) |

Answer model `qwen3.5:4b-q4_K_M`, judge `qwen3.5:4b-q8_0` (same model family as the answer model, so its verdicts may be generous). Run on an NVIDIA DGX A100 at my college (one A100 GPU). The model itself refused 15 of the 15 unanswerable questions and, by mistake, 3 of the 63 answerable ones.
<!-- /results:answers -->

### A harder test: 318 questions from a public data set

The English part of [ViDoRe V3 HR](https://huggingface.co/datasets/vidore/vidore_v3_hr) (CC BY 4.0): European Commission
reports. People wrote 167 of the questions and a language model 151; people checked the pages and wrote the answers, which a
model then merged into one per question. 118 questions chose how much text the model reads around each match, by a rule
written before the run; the other 200 checked the choice once.

<!-- results:hr_answers -->
| What the model reads | Correct of 118 (choosing) | Correct of 200 (final) | Characters per question |
|---|---|---|---|
| The matching chunks only (400 characters each) | 25 | 56 | 1,957 |
| **+ one chunk before and after** (used) | 36 | 73 | 4,533 |
| + two chunks before and after | 38 | - | 6,789 |
| Chunks of 800 characters | 29 | - | 3,858 |
| Chunks of 1,200 characters | 38 | - | 5,634 |

Of the 200 final questions, 22 were answered correctly only with the chosen setting and 5 only without it (sign test, p = 0.0015). Judge: `gemma4:31b`. Run on an NVIDIA DGX A100 at my college (one A100 GPU).
<!-- /results:hr_answers -->

The scores are far lower than on the project's own questions: many of these need several pages. Search results on the same
data: [docs/evaluation.md](docs/evaluation.md#a-public-question-set-rules-fixed-before-the-run).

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
Rank Fusion, then reranked by a cross-encoder), the chunks before and after each match, and a
grounded prompt that asks the model to cite passage numbers and to say when the answer is not there. Chunks never cross a page, so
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
  person. One expected answer (q061) was corrected after that check; the app had refused q061 in the
  run of that time, so no score changed. Treat a gap of one or two questions as noise.
- The latencies and the model comparison were measured before the model also read the text around each match, and with a
  refusal limit that the app no longer uses ([why](docs/decisions.md#refusal-threshold)).
- On the public questions the re-ranker did not find the right page more often than the search without it.
- The chunking, search mode and reranker were all chosen on the same 63 answerable
  questions they are reported on, so the final numbers are optimistic. Cross-validating the pick
  among the four setups gives the same hit@5 (0.952), because the reranked setup wins on every fold;
  chunk size and reranker were not cross-validated.
- Scanned PDFs without a text layer are processed without text (no OCR), so nothing in them is found.
  Add the pages as images instead.
- Follow-up questions are retrieved on their own text, so "and during probation?" retrieves
  worse than a self-contained question.
- A question with an attached image goes to the vision model without searching documents.
- The judge (`qwen3.5:4b-q8_0`) is from the same family as the model it judges (`qwen3.5:4b-q4_K_M`),
  which is a real weakness. A larger model of another family (`gemma4:31b`) marked the same 60 answers without
  seeing the judge's verdicts: they agreed on 48. It is stricter and would call 48 of 63 answers correct instead of 57. No
  person has checked these marks.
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
