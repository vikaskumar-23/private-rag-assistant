# Development

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | 0.14+ | Installs Python 3.12 and the locked dependencies |
| Node.js | 22 (used in CI) | For the web app |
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
| `VITE_SHOWCASE` | `1` builds the static recorded demo (no backend); set by `npm run build:showcase` |
| `VITE_HOSTED` | `1` builds the site of the hosted demo, with accounts; set by `npm run build:hosted` |
| `VITE_REPO_URL` | Public repository link in the showcase; empty hides it |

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
uv run python -m evals.reproduce          # the main evaluation (its benchmark takes a couple of hours)
uv run python -m evals.run_retrieval      # retrieval setups + refusal threshold
uv run python -m evals.run_answers        # answer quality with the local judge
uv run python -m evals.benchmark_models   # speed / memory / quality per model
uv run python -m evals.render_results     # refresh the tables in README.md and docs/
```

## Showcase build

A static page that replays a recorded session, with no server behind it:
<https://privaterag-showcase.vercel.app>.

```bash
cd api && uv run python scripts/record_showcase.py      # capture a real local session
cd web && npm run build:showcase                         # static demo in web/dist
```

## Browser checks

`web/scripts/layout-check.sh [url]` opens the showcase in a 600 px high window, asks four recorded
questions and opens a source page, at 1440 and 390 px wide, and fails if the page itself scrolls.
Only the chat, the source page and the panels may scroll. It needs agent-browser and a running
showcase build (`npm run build:showcase && npx vite preview --port 5181`).

`web/scripts/prod-check.sh [url] [folder]` checks the hosted demo: the samples and one typed
question signed out, then, with a throwaway account it deletes again, adding and processing a PDF, a
cited answer and signing out. `PRAG_CHECK_SIGNED_OUT_ONLY=1` stops before the account.

## The hosted demo

`api/hosted/modal_app.py` runs the same backend on Modal with accounts on; the web build for it is
`npm run build:hosted` (Vercel project `privaterag-app`). Deploy from `api/` with the Modal tokens in
the environment: `modal deploy hosted/modal_app.py`.

![The sign-in dialog of the hosted demo](images/sign-in.png)

- **web** (CPU): the FastAPI app, no models. Each account's data is a local working copy saved to a
  small Modal Volume by `hosted/saving.py` and `hosted/storage.py` (new versions, pointer file switched last). During a
  redeploy the old and the new container run side by side for a while. The one that saves second
  adds the other one's rows to its own copy first (`hosted/merge.py`), so neither side's accounts,
  chats or documents are lost. A document that was processed in the other container shows as added
  again and needs Process documents once more.
- **worker** (one T4, or an L4 when no T4 is free): Ollama, the re-ranker and Whisper, models baked
  into the image. It scales to zero after 1 idle minute (a start takes about
  25 s, so a short tail saves GPU time). The L4 fallback did not shorten the wait:
  every measured cold start got a T4 within seconds. The wait (237 and 241 s) was the CUDA driver
  compiling Ollama's GPU kernels for the T4 at each start; reading the 3.2 GB of weights took 2-4 s.
  The image now compiles them once at build time on a T4 into `CUDA_CACHE_PATH` (48 MB): two true
  cold starts then took 27 and 24 s. The first answer after a start still took 38-49 s: the build
  warm-up used tiny inputs, real questions need kernels for other sizes, and the boot loaded the chat
  model with a smaller context than real chats (8192), forcing a reload. Warming with realistic sizes
  and the same context, and loading the re-ranker during boot, brought it to 4 s (query embedding
  24.9 -> 0.1 s, first token 9.0 -> 0.5 s); the GPU is ready after about 35 s. An L4 build step
  waited 12 minutes for a free L4, so there is none; an L4 start may still compile its kernels (not
  measured). The page asks it to start and polls `/api/worker/status`, so no web
  request (capped at 150 s by the host) waits through a cold start.
- Stop: the page calls `POST /api/sessions/{id}/stop`, the web function tells the worker
  (`Worker.stop_chat`), and the worker ends the model's answer at its next word. Two shorter ways
  were tried on the hosted demo and do not work. Closing the connection reaches Modal only when the
  caller is connected to it directly: Vercel's rewrite reads the answer to its end. And closing the
  worker's stream does not end its generator. Modal's own cancel would shut the container down,
  because one container serves several calls at once. An answer whose page is closed without Stop is
  written to its end.
- The site reaches the backend through a Vercel rewrite of `/api`, so the sign-in cookie is
  first-party.
- Secrets (`PRAG_TOKEN_SECRET`, `PRAG_ADDRESS_SECRET`) live in the Modal Secret `privaterag-hosted`,
  never in the repository.
- Sign in with Google: `GOOGLE_CLIENT_ID` in `modal_app.py` (public, there is no client secret; empty
  turns the feature off). The site's address must be among the client's authorised JavaScript origins
  in the Google Cloud console. `google-auth` is in its own dependency group, installed after the image's
  GPU build step so that adding it did not run that step again.
- `vercel.json` allows Google's sign-in script, frame and style file for the host
  `privaterag-app.vercel.app` only; the showcase keeps the 'self'-only policy. Google's script also
  writes inline styles for a stand-in it shows until its frame loads. They stay blocked, so the browser
  console reports them; `web/src/index.css` styles the stand-in.
- Stored for an account: email, password hash (none for a Google-only account), Google's account id
  if Google is used, and when it was made. Google's token, name and picture are not stored.
- Limits: 30 questions a day per account, 10 without an account per address, a server-wide daily cap,
  20 documents and 50 MB (documents and chat images) per account, 2 MB per audio file. New accounts:
  10 a day per address and 100 in all. A question that is refused or fails before the first word is
  not counted.
- Shares, so that one caller with made-up addresses cannot use up the day for everyone (`AccountSettings`
  in `config.py`): all visitors without an account together get at most 60% of the day's questions and
  GPU time, one account or address at most 50% of the GPU time, and one connecting address at most 80%
  of the questions, GPU time and new accounts. Visitors of the website all connect through Vercel's
  addresses, which is why the last share is that high. The time the GPU is awake counts for whoever
  asked it for something last.
- Chats without an account are temporary: when more than 20 visitors are open, the one idle for longest
  is closed and its copy deleted, but never while one of its requests is running.
- If a save to the Volume fails, the request still succeeds and the log has the error. The change is
  stored with the next save that works.
- Ten wrong passwords block the address and the email for 15 minutes. The address alone would not be
  enough: a caller who skips the website can make it up. Google sign-in still works meanwhile.
- Signing out ends every session of the account, on all devices. Addresses are kept only as a keyed
  hash, for today and yesterday.
- Uploaded PDFs are first read in a child process with a 120 s time limit and, on Linux, a 1 GB memory
  limit; the web function itself has a hard 3 GB memory limit.
- Vercel's free plan allows 100 deployments a day; `vercel.json` builds only `main`.

### What the hosted demo can cost

Modal bills per second. Rates from `modal billing rates` on 25 Dec: L4 $0.74/h, T4 $0.54/h, CPU
$0.0473 per core-hour, memory $0.008 per GiB-hour, Volume $0.09 per GiB-month. The account has a $25
monthly limit, so the worst case below must stay under it (see the measurement under the table).

| Part | Worst case | Per month |
|---|---|---|
| GPU worker, all on an L4 | 25 min/day cap + 5 min overshoot, at $0.90/h (GPU, 7.75 GiB RAM, 2 cores) | $13.45 |
| Web function, never asleep | 0.125 core + up to 1 GiB, $0.014/h for 720 h | $10.02 |
| Volume | capped at 4.5 GB | $0.41 |
| **Total** | | **$23.87** |

That is the month from 1 January. Through 31 December the cap is 60 minutes a day
(`gpu_seconds_per_day` in `hosted/remote.py` picks it by UTC date, so nothing has to be undone):
December had $1.43 billed when this was set, and its last 7 days cost at most $6.80 of GPU
(65 min/day at $0.90/h) plus $2.34 of web function, about $10.57 for the month.

The cap is on GPU time, not only on starts: each start books 141 seconds at once (boot, the idle
minute, and what Modal bills on top) and the working time after the boot is added as model calls end
(`hosted/remote.py`, `WorkerStatus`), kept in the accounts database so a restart does not reset it. A cap on starts alone would not bound processing, which keeps one
start awake for as long as files arrive. The overshoot is the last idle tail plus a call that began
before the limit. Past the cap the page says so and when
answers return.

**Where the 141 seconds come from.** Until 27 Dec 2026 a start booked only its idle minute. Modal's
bill of that day (at $0.54/h) showed more than the `gpu_time` table:

| Same time | Starts | App | Modal | Missing per start |
|---|---|---|---|---|
| 12:00 to 13:00 UTC, questions asked after most starts | 8 | 1,006 s | 1,267 s | 33 s |
| Earlier that day, GPU started, no finished call booked | 2 | 120 s | 282 s | 81 s |

The boot of a start without a question was lost if the web function went to sleep before the next
start: 25 such starts a day would have been about an hour of GPU, more than the $25 a month allows.
Now a start books 60 s idle + 33 s that Modal bills for every start (not explained) + 48 s boot. In
return, the first 48 s after a start are not counted again as working time. The two figures come from
only ten starts, so compare the count with the bill again after a busy month.
