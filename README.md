# PrivateRAG

[![CI](https://github.com/vikaskumar-23/private-rag-assistant/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vikaskumar-23/private-rag-assistant/actions/workflows/ci.yml)

A document assistant that runs entirely on your own computer. Add PDFs or images, ask a question by
typing or speaking, and get an answer that cites the page it came from. If your documents don't
contain the answer, it says so.

**[Live demo](https://privaterag-app.vercel.app)** (no account needed for the sample documents) ·
[Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md)

![An answer with a numbered citation, and the cited page open beside it with the passage highlighted](docs/images/chat.png)

## Key results

| What was measured | Result |
|---|---|
| Correct page among the top 5 search results | **84.1% → 95.2%** after adding BM25 and cross-encoder re-ranking to vector search |
| Correct answers, 63 answerable questions | **90.5%**, graded by a local model |
| Correct refusals, 15 unanswerable questions | **15 of 15** |
| Harder public test, 200 questions on long reports | **56 → 73 correct** after giving the model the text around each match |

## Features

- Answers stream in with numbered citations. Clicking one opens the page with the passage highlighted.
- Search combines keywords (BM25) and meaning (vectors), then a cross-encoder re-ranks the results.
- A local vision model describes images so that they can be searched like text. You can also attach an
  image to a question.
- Voice questions are transcribed locally with Whisper, and you can edit the text before sending.
- You can switch to any chat model installed in Ollama. Chats are saved and survive a restart.
- An Experiments page shows the evaluation results inside the app.

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, SQLite, ChromaDB |
| Models | Ollama (Qwen 3.5 4B, nomic-embed-text), `bge-reranker-base`, faster-whisper |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS |
| Testing and delivery | pytest, Docker Compose, GitHub Actions; the demo runs on Modal (GPU) and Vercel |

## How it works

```mermaid
flowchart LR
  UI["React app"] -- "REST + SSE" --> API["FastAPI"]
  API --> RET["Retriever<br/>BM25 + vector, RRF, cross-encoder"]
  RET --> CH[("ChromaDB")]
  RET --> SQL[("SQLite")]
  API --> OLL["Ollama<br/>chat, vision, embeddings"]
  API --> ASR["faster-whisper"]
```

1. Each document is split into chunks of 400 characters. A chunk never crosses a page, so every
   citation points to exactly one page.
2. For a question, vector search and BM25 each return candidates. Reciprocal Rank Fusion merges the
   two lists and a cross-encoder re-ranks them.
3. The best chunks, with the text just before and after them, go to the chat model. The prompt tells
   it to cite passage numbers and to say when the answer is not there.

More detail: [docs/architecture.md](docs/architecture.md).

## Evaluation

I compared four search setups on 63 answerable questions about 6 PDFs (310 pages). A CI job fails
if search quality drops.

<!-- results:retrieval -->
| Setup | Hit@1 | Hit@5 | MRR | Median latency |
|---|---|---|---|---|
| 1. Fixed chunks + vector | 61.9% | 84.1% (53 of 63) | 0.714 | 1 ms |
| 2. Semantic chunks + vector | 55.6% | 81.0% (51 of 63) | 0.671 | 2 ms |
| 3. Best chunks + hybrid (BM25 + vector, RRF) | 63.5% | 87.3% (55 of 63) | 0.745 | 9 ms |
| **4. Setup 3 + cross-encoder rerank** (app default) | 65.1% | 95.2% (60 of 63) | 0.771 | 3994 ms |

Fixed chunks: 400 characters with 75 overlap, the best size in the sweep. A gap of one or two questions out of 63 is within noise.
<!-- /results:retrieval -->

Re-ranking raises hit@5 from 87.3% to 95.2% but adds about 3 seconds per question on a laptop CPU.
The median time to a full answer on a laptop with an RTX 3060 (6 GB) is 7.3 seconds.

I also tested the app on 318 public questions about European Commission reports, compared six local
model builds and measured each stage's latency. Methods, full tables and caveats are in
[docs/evaluation.md](docs/evaluation.md).

![The Experiments page of the app](docs/images/experiments.png)

## Run it locally

Install [Ollama](https://ollama.com) and [Docker](https://www.docker.com), then:

```bash
ollama pull nomic-embed-text
ollama pull qwen3.5:4b-q4_K_M
docker compose up --build        # http://localhost:5181
```

Without Docker, use two terminals ([uv](https://docs.astral.sh/uv/) and Node.js 22):

```bash
cd api && uv sync && uv run uvicorn app.main:create_app --factory --port 8101
```

```bash
cd web && npm install && npm run dev          # http://localhost:5181
```

After the models are downloaded, nothing is sent to the internet. Without a GPU, set
`PRAG_NUM_GPU=0`; it works on the CPU, but slower. Tests and configuration:
[docs/development.md](docs/development.md).

## Project structure

```
api/app/        FastAPI backend: ingestion, retrieval, chat
api/evals/      evaluation scripts
api/reports/    committed results; the evaluation tables are generated from these
api/hosted/     deployment of the online demo
web/            React frontend
docs/           architecture, decisions, evaluation, development, API
```

## Documentation

- [Architecture](docs/architecture.md): components and the path of a question
- [Decisions](docs/decisions.md): each technical choice, the alternatives and the evidence
- [Evaluation](docs/evaluation.md): test sets, methods and all results
- [Development](docs/development.md): setup, configuration, tests and deployment
- [API](docs/api.md): endpoints

## Limitations

- **The online demo runs on a rented server**, so use only sample or public files there. Its GPU
  sleeps when idle and takes about 35 seconds to wake.
- The project's own test set is small. A language model drafted the questions and a second one
  checked them, not a person.
- A language model also graded the answers. A stricter one from another family accepted 48 of 63
  answers instead of 57.
- Text inside scanned PDFs is not read (no OCR). Adding the pages as images works.
- A follow-up question is searched on its own words, so "and during probation?" finds less than a
  complete question.
- A question with an attached image is answered from the image only, without searching the documents.

## License

[MIT](LICENSE)
