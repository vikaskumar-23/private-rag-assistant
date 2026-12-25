# Development

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | 0.14+ | Installs Python 3.12 and the locked dependencies |
| Node.js | 20+ (22 used in CI) | For the web app |
| [Ollama](https://ollama.com) | 0.40+ | Runs the chat, vision and embedding models |
| Docker Desktop | optional | Only for `docker compose up` |

Pull the models once (about 20 GB for the full benchmark set; the first two are enough to use the app):

```bash
ollama pull nomic-embed-text
ollama pull qwen3.5:4b-q4_K_M
# for the benchmark
ollama pull qwen3.5:4b-q8_0
ollama pull ministral-3:3b-instruct-2512-q4_K_M
ollama pull ministral-3:3b-instruct-2512-q8_0
ollama pull llama3.2:3b-instruct-q4_K_M
ollama pull llama3.2:3b-instruct-q8_0
```

The cross-encoder reranker and the Whisper `small` model download from Hugging Face on first
use (into the Hugging Face cache and `api/data/models/`). After that nothing leaves the machine.

## Run locally

```bash
# API on http://localhost:8101 (docs at /docs)
cd api
uv sync
uv run uvicorn app.main:create_app --factory --port 8101

# Web app on http://localhost:5181
cd web
npm install
npm run dev
```

Or both in containers, with Ollama still on the host:

```bash
docker compose up --build
```

On Linux, make Ollama reachable from containers with `OLLAMA_HOST=0.0.0.0 ollama serve`.

### Configuration

Every tunable value is in [`api/config.yaml`](../api/config.yaml). Environment overrides:

| Variable | Effect |
|---|---|
| `OLLAMA_BASE_URL` | Where Ollama listens (default `http://localhost:11434`) |
| `PRAG_DATA_DIR` | Uploads, SQLite, ChromaDB and caches (default `api/data`) |
| `PRAG_CORS_ORIGINS` | Comma-separated allowed browser origins |
| `PRAG_NUM_GPU` | `0` runs every model on the CPU (slower, but leaves the GPU free) |
| `PRAG_CONFIG` | Path to an alternative `config.yaml` |
| `VITE_API_BASE_URL` | API address baked into the web build |
| `VITE_SHOWCASE` | `1` builds the static recorded demo (no backend) |
| `VITE_REPO_URL` | Public repository link in the showcase; empty hides the link and the clone instruction |

## Tests and checks

```bash
cd api
uv run ruff check . && uv run ruff format --check .
uv run pytest                      # no Ollama needed: tests use fakes

cd web
npm run lint && npm run format:check && npm run typecheck
npm test
npm run build
```

CI (`.github/workflows/ci.yml`) runs the same checks, then the retrieval regression gate:
it installs a pinned Ollama on the runner, embeds a small fixed corpus on the CPU with
`nomic-embed-text`, and fails if hit@5 or MRR fall more than `eval.ci_tolerance` below
[`api/evals/ci_baseline.json`](../api/evals/ci_baseline.json). It also builds both Docker images.

## Evaluation

See [evaluation.md](evaluation.md). In short:

```bash
cd api
uv run python -m evals.reproduce          # everything (the benchmark takes a couple of hours)
uv run python -m evals.run_retrieval      # retrieval setups + refusal threshold
uv run python -m evals.run_answers        # answer quality with the local judge
uv run python -m evals.benchmark_models   # speed / memory / quality per model
uv run python -m evals.render_results     # refresh the tables in README.md and docs/
```

## Showcase build

```bash
cd api && uv run python scripts/record_showcase.py      # capture a real local session
cd web && npm run build:showcase                         # static demo in web/dist
```

## Layout check

`web/scripts/layout-check.sh [url]` opens the showcase in a 600 px high window, asks four recorded
questions and opens a source page, at 1440 and 390 px wide, and fails if the page itself scrolls.
Only the chat, the source page and the panels may scroll. It needs agent-browser and a running
showcase build (`npm run build:showcase && npx vite preview --port 5181`).

## The hosted copy

`api/hosted/modal_app.py` runs the same backend on Modal with accounts on; the web build for it is
`npm run build:hosted` (Vercel project `privaterag-app`). Deploy from `api/` with the Modal tokens in
the environment: `modal deploy hosted/modal_app.py`.

- **web** (CPU): the FastAPI app, no models. Each account's data is a local working copy saved to a
  small Modal Volume by `hosted/storage.py` (new versions, pointer file switched last).
- **worker** (one T4): Ollama, the re-ranker and Whisper, models baked into the image. It scales to
  zero after 2 idle minutes. The page asks it to start and polls `/api/worker/status`, so no web
  request (capped at 150 s by the host) waits through a cold start.
- The site reaches the backend through a Vercel rewrite of `/api`, so the sign-in cookie is
  first-party.
- Secrets (`PRAG_TOKEN_SECRET`, `PRAG_ADDRESS_SECRET`) live in the Modal Secret `privaterag-hosted`,
  never in the repository.
- Limits: 30 questions a day per account, 10 without an account per address, a server-wide daily cap,
  20 documents and 50 MB per account.
