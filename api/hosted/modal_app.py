"""The hosted copy of PrivateRAG on Modal: a CPU web function and a T4 GPU worker.

    modal deploy hosted/modal_app.py        (from the api/ folder, with the tokens in the env)

- web: the same FastAPI app as on a laptop, with accounts on. It holds no models, so signing in,
  browsing documents and reading old chats never wake the GPU. Each account's data is kept on a
  small Volume through hosted/storage.py (local working copy, pointer switched last).
- worker: Ollama (chat, vision, embeddings), the re-ranker and Whisper, on one T4. It scales to
  zero after one idle minute; at most one runs. Models are baked into the image at build time.
Cost guards: one container of each, short idle windows, per-account and per-address question
limits and a server-wide daily cap (kept on the Volume, so they survive scaling to zero).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import modal

API_DIR = Path(__file__).resolve().parent.parent
OLLAMA_VERSION = "v0.40.25"
CHAT_MODEL = "qwen3.5:4b-q4_K_M"
EMBED_MODEL = "nomic-embed-text"
RERANKER = "BAAI/bge-reranker-base"
SAMPLES = ["postgresql-17-backup-and-restore.pdf", "irs-pub-15b.pdf", "nist-sp-800-63b-4.pdf"]
CHAT_NUM_CTX = 8192  # config.yaml chat.num_ctx: Ollama reloads a model when it changes
# Sign in with Google. A client id is public: the browser sends it to Google. There is no secret.
GOOGLE_CLIENT_ID = "418138468564-vcfkeoafj9ri8611fm15j79msppgchbm.apps.googleusercontent.com"
WORKER_IDLE_S = 60  # a start takes ~25 s, and each start books its whole idle tail
VOLUME_CAP_BYTES = 4_500_000_000


def _python_deps(group: str | None = None) -> list[str]:
    """The app's own dependencies, or those of one dependency group."""
    import tomllib

    project = tomllib.loads((API_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    deps = project["dependency-groups"][group] if group else project["project"]["dependencies"]
    return [d.split(";")[0].strip() for d in deps]


def _start_ollama() -> None:
    subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import httpx

    for _ in range(120):
        try:
            httpx.get("http://127.0.0.1:11434/api/version", timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.5)
    raise RuntimeError("Ollama did not start")


def _warm_cuda_kernels(gpu: str) -> None:
    """Build step on a GPU: run both models on inputs of the sizes the app sends, so the CUDA
    driver compiles their kernels into CUDA_CACHE_PATH, which is saved in the image. Without it
    every cold start spent about 220 s compiling (measured: 73 s embed + 152 s chat model; 2.5 s
    + 3.7 s with the cache). Kernels depend on input size, so tiny inputs alone left the first
    real question slow (query embedding 24.9 s, first token 9.0 s)."""
    import httpx

    _start_ollama()
    base = "http://127.0.0.1:11434/api"
    query = "search_query: What is the minimum password length for single-factor authentication?"
    passage = (
        "search_document: " + "Verifiers SHALL require passwords of at least 15 characters. " * 30
    )
    for batch in ([query], [query] * 2, [passage] * 8, [passage] * 32):
        httpx.post(f"{base}/embed", json={"model": EMBED_MODEL, "input": batch}, timeout=900)
    for words in (5, 400, 1200, 2500):  # from a plain chat to a full RAG prompt
        prompt = "The policy says passwords matter. " * (words // 5)
        body = {
            "model": CHAT_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": 32, "num_ctx": CHAT_NUM_CTX},
        }
        httpx.post(f"{base}/generate", json=body, timeout=900).raise_for_status()
    print(f"CUDA kernels compiled on {gpu}")


def _download_models() -> None:
    from faster_whisper import download_model
    from huggingface_hub import snapshot_download

    snapshot_download(RERANKER)
    download_model("small", output_dir="/models/whisper-small")


def _build_samples() -> None:
    """The sample documents, processed at build time so signed-out visitors can ask at once."""
    import shutil
    import sys

    sys.path.insert(0, "/root/api")
    _start_ollama()
    from app.config import load_settings
    from app.services.ingest import process_documents, start_processing
    from app.state import AppState

    settings = load_settings()
    paths = settings.paths.model_copy(update={"data_dir": "/samples"})
    settings = settings.model_copy(update={"paths": paths})
    state = AppState.create(settings, reranker=object(), transcriber=object())
    from app import repo

    with state.connect() as conn:
        for name in SAMPLES:
            doc_id = name.removesuffix(".pdf").replace(".", "-")
            shutil.copy(f"/root/api/evals/corpus/{name}", state.uploads_dir / f"{doc_id}.pdf")
            repo.create_document(conn, doc_id, name)
    process_documents(state, start_processing(state) or [])
    state.close()


image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("curl", "zstd")
    .run_commands(
        f"curl -fsSL https://github.com/ollama/ollama/releases/download/{OLLAMA_VERSION}/"
        "ollama-linux-amd64.tar.zst | tar --zstd -x -C /usr/local "
        "--exclude='lib/ollama/rocm*' --exclude='lib/ollama/vulkan*'"
    )
    .run_commands(
        "(ollama serve > /tmp/ollama.log 2>&1 &) && sleep 5"
        f" && ollama pull {CHAT_MODEL} && ollama pull {EMBED_MODEL}"
    )
    .env({"CUDA_CACHE_PATH": "/models/cuda-cache", "CUDA_CACHE_MAXSIZE": str(4 * 2**30)})
    .pip_install(*(_python_deps() if modal.is_local() else []))  # read where pyproject is
    .run_function(_warm_cuda_kernels, gpu="T4", kwargs={"gpu": "T4"})
    # shortcut: no L4 step; a build waiting for a free L4 blocked the deploy for 12 min. The T4
    # needed JIT, so this Ollama build likely ships newer-GPU kernels, e.g. L4 (not measured).
    .env({"HF_HOME": "/models/hf", "HF_HUB_DISABLE_XET": "1"})
    .run_function(_download_models)
    # Only the web function needs it. Added here, not above, so the GPU build step is not rerun.
    .pip_install(*(_python_deps("google") if modal.is_local() else []))
    .add_local_dir(
        API_DIR,
        "/root/api",
        copy=True,
        ignore=["data", ".venv", "**/__pycache__", "tests", ".pytest_cache"],
    )
    .run_function(_build_samples)
)

app = modal.App("privaterag")
volume = modal.Volume.from_name("privaterag-data", create_if_missing=True)
secrets = [modal.Secret.from_name("privaterag-hosted")]


def _model_blobs() -> dict[str, list[Path]]:
    """Ollama's weight files per model, from its manifests."""
    import json

    root = Path.home() / ".ollama" / "models"
    blobs = {}
    for name in (CHAT_MODEL, EMBED_MODEL):
        model, _, tag = name.partition(":")
        manifest = root / "manifests" / "registry.ollama.ai" / "library" / model / (tag or "latest")
        layers = json.loads(manifest.read_text())["layers"]
        blobs[name] = [root / "blobs" / layer["digest"].replace(":", "-") for layer in layers]
    return blobs


@app.function(image=image, gpu="T4", timeout=1200)
def probe_boot() -> dict:
    """Measurement only (`modal run hosted/modal_app.py::probe_boot`): load both models twice with
    a large CUDA kernel cache, restarting Ollama in between. A fast second load means the boot
    time is the CUDA driver compiling kernels, which a saved cache can skip."""
    import httpx

    sys.path.insert(0, "/root/api")
    from app.rag.llm import OllamaClient

    env = {**os.environ, "CUDA_CACHE_MAXSIZE": str(4 * 2**30), "CUDA_CACHE_PATH": "/tmp/cuda"}
    out: dict = {}
    for attempt in ("first", "second"):
        log = open(f"/tmp/ollama-{attempt}.log", "w")  # noqa: SIM115
        server = subprocess.Popen(["ollama", "serve"], stdout=log, stderr=log, env=env)
        while True:
            try:
                httpx.get("http://127.0.0.1:11434/api/version", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        client = OllamaClient("http://127.0.0.1:11434", 600, "10m")
        started = time.time()
        client.embed(EMBED_MODEL, ["warm up"])
        out[f"{attempt}_embed_s"] = round(time.time() - started, 1)
        started = time.time()
        client.chat(
            CHAT_MODEL, [{"role": "user", "content": "Say ok."}], options={"num_predict": 1}
        )
        out[f"{attempt}_chat_s"] = round(time.time() - started, 1)
        server.terminate()
        server.wait()
        time.sleep(2)
    du = subprocess.run(["du", "-sm", "/tmp/cuda"], capture_output=True, text=True).stdout
    out["cuda_cache_mb"] = du.split()[0] if du else "0"
    print(out)
    for line in Path("/tmp/ollama-first.log").read_text().splitlines():
        if any(k in line for k in ("inference compute", "compute=", "library=", "started in")):
            print(line[:300])
    return out


@app.cls(
    image=image,
    gpu=["T4", "L4"],  # an L4 only when no T4 is free
    max_containers=1,
    scaledown_window=WORKER_IDLE_S,
    timeout=600,
)
@modal.concurrent(max_inputs=8)
class Worker:
    @modal.enter()
    def start(self) -> None:
        import subprocess
        import sys
        import threading

        booted = time.time()
        phases: list[str] = []

        def mark(name: str) -> None:  # boot timing per step, printed once ready
            phases.append(f"{name} {time.time() - booted:.1f}")

        sys.path.insert(0, "/root/api")
        from app.config import load_settings
        from app.rag.llm import OllamaClient
        from app.rag.retrieve import Reranker
        from app.speech import Transcriber

        mark("imports")
        _start_ollama()
        mark("ollama")
        settings = load_settings()
        self.client = OllamaClient("http://127.0.0.1:11434", 300, "10m")
        self.reranker = Reranker(RERANKER, "cuda")
        # The re-ranker loads lazily (torch import, weights, CUDA start); without this the first
        # question paid for it. Warm it while Ollama loads its models.
        warm = threading.Thread(target=self.reranker.score, args=("warm up", ["warm up"]))
        warm.start()
        mark("reranker")
        whisper = settings.whisper.model_copy(update={"model": "/models/whisper-small"})
        self.transcriber = Transcriber(whisper, Path("/models"))
        mark("whisper")
        self.client.embed(EMBED_MODEL, ["warm up"])  # load the models before the first visitor
        mark("embed model")
        self.client.chat(
            CHAT_MODEL,
            [{"role": "user", "content": "Say ok."}],
            options={"num_predict": 1, "num_ctx": settings.chat.num_ctx},  # as real chats do
        )
        mark("chat model")
        warm.join()
        mark("reranker warm")
        query = ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"]
        self.gpu = subprocess.run(query, capture_output=True, text=True).stdout.strip()
        print("boot steps (s since start): " + ", ".join(phases))
        print(f"worker ready on {self.gpu} after {time.time() - booted:.1f} s")

    @modal.method()
    def ping(self) -> str:
        return self.gpu

    @modal.method()
    def list_models(self) -> list[dict]:
        from dataclasses import asdict

        return [asdict(m) for m in self.client.list_models() if m.name == CHAT_MODEL]

    @modal.method()
    def chat(self, model: str, messages: list, options: dict | None = None, format=None) -> str:
        return self.client.chat(model, messages, options=options, format=format)

    @modal.method()
    def chat_stream(self, model: str, messages: list, options: dict | None = None):
        started, first = time.time(), None
        for part in self.client.chat_stream(model, messages, options=options):
            first = first or time.time() - started
            yield part.content, part.done, part.stats
        print(f"timing chat: first token {first or 0:.1f} s, all {time.time() - started:.1f} s")

    @modal.method()
    def embed(self, model: str, inputs: list[str], options: dict | None = None) -> list:
        started = time.time()
        vectors = self.client.embed(model, inputs, options)
        print(f"timing embed {len(inputs)} texts: {time.time() - started:.1f} s")
        return vectors

    @modal.method()
    def rerank(self, query: str, texts: list[str]) -> list[float]:
        started = time.time()
        scores = self.reranker.score(query, texts)
        print(f"timing rerank {len(texts)} texts: {time.time() - started:.1f} s")
        return scores

    @modal.method()
    def transcribe(self, data: bytes, name: str) -> dict:
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=Path(name).suffix) as f:
            f.write(data)
            f.flush()
            return self.transcriber.transcribe(f.name)


@app.function(
    image=image,
    volumes={"/vol": volume},
    secrets=secrets,
    max_containers=1,
    scaledown_window=300,
    timeout=600,
    cpu=0.125,  # billed for the request when idle; bursts above it when busy
    memory=(512, 3072),  # measured 356 MB in use; a hard limit so a leak cannot run up costs
)
@modal.concurrent(max_inputs=32)
@modal.asgi_app()
def web():
    import os
    import sys
    from datetime import UTC, datetime

    sys.path.insert(0, "/root/api")
    from fastapi import Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import JSONResponse

    from app.auth.store import AccountStore
    from app.config import load_settings
    from app.main import create_app
    from app.rag.llm import ModelInfo
    from app.state import AppState
    from hosted.remote import (
        GpuLimitError,
        RemoteOllama,
        RemoteReranker,
        RemoteTranscriber,
        WorkerStatus,
        gpu_seconds_per_day,
    )
    from hosted.storage import Storage

    worker = Worker()
    storage = Storage(Path("/vol"), Path("/tmp/live"), commit=volume.commit, reload=volume.reload)

    settings = load_settings()
    settings.accounts.enabled = True
    settings.accounts.sample_dir = "/samples"
    settings.accounts.google_client_id = GOOGLE_CLIENT_ID
    # Questions cost GPU time, which the daily GPU cap bounds; this cap keeps the shares fair.
    settings.accounts.server_questions_per_day = 100
    # A college or a phone network shares one address, so several people can sign up from it.
    settings.accounts.signups_per_address_per_day = 10
    settings.cors_origins = [o for o in os.environ.get("PRAG_CORS_ORIGINS", "").split(",") if o]
    paths = settings.paths.model_copy(update={"data_dir": "/tmp/app"})
    settings = settings.model_copy(update={"paths": paths})

    def saved(user: str, chroma: bool) -> None:
        if storage.save(user, chroma=chroma) and user != "_accounts":
            # Rows from the other container of a redeploy came in: search the same documents.
            fastapi_app.state.accounts.users.get(user)[0].reload_index()

    accounts_db = storage.open_live("_accounts") / "privaterag.sqlite"
    gpu_log = AccountStore(accounts_db)

    class GpuBudget:  # today's GPU time, kept with the accounts so a restart does not reset it
        def gpu_today(self) -> tuple[float, int]:
            return gpu_log.gpu_today()

        def add_gpu(self, seconds: float, start: bool = False) -> None:
            gpu_log.add_gpu(seconds, start)
            saved("_accounts", False)

    status = WorkerStatus(
        worker,
        idle_s=WORKER_IDLE_S,
        budget=GpuBudget(),
        # Daily GPU cap by UTC date; docs/development.md "What the hosted copy can cost".
        limit_s=lambda: gpu_seconds_per_day(datetime.now(UTC).date()),
    )
    template = AppState.create(
        settings,
        ollama=RemoteOllama(
            worker, status, [ModelInfo(CHAT_MODEL, 3_300_000_000, "4.7B", "Q4_K_M", True, False)]
        ),
        reranker=RemoteReranker(worker, status),
        transcriber=RemoteTranscriber(worker, status),
    )

    hosting = {
        "users_root": Path("/tmp/live"),
        "prepare_user": storage.open_live,
        "saved": saved,
        "forget_user": storage.forget,
        "catch_up": lambda: storage.catch_up("_accounts"),
        "store_path": accounts_db,
    }
    template.hosting = hosting  # read by create_app when accounts are on
    fastapi_app = create_app(template)

    @fastapi_app.post("/api/worker/start")
    def start_worker() -> dict:
        try:
            status.start()
        except GpuLimitError as exc:
            return {"state": "limit", "detail": str(exc)}
        return {"state": status.state(), "gpu": status.gpu}

    @fastapi_app.get("/api/worker/status")
    def worker_status() -> dict:
        state = status.state()
        if state == "asleep" and status.over_limit():
            return {"state": "limit", "waited_s": 0}
        waited = time.time() - status.started_at if state == "starting" else 0
        return {"state": state, "waited_s": round(waited), "gpu": status.gpu}

    @fastapi_app.middleware("http")
    async def save_after_writes(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/documents":
            used = await run_in_threadpool(storage.total_bytes)
            if used > VOLUME_CAP_BYTES:  # keep the Volume well inside the free storage
                return JSONResponse({"detail": "The hosted copy is full. Try the samples."}, 507)
        response = await call_next(request)
        user = getattr(request.state, "user_id", None)
        path = request.url.path
        if request.method in ("POST", "PUT", "DELETE") and response.status_code < 400:
            if path.startswith("/api/auth/") and path != "/api/auth/refresh":
                await run_in_threadpool(saved, "_accounts", False)  # before the response
            elif user and path != "/api/documents/process":
                chroma = request.method == "DELETE" and path.startswith("/api/documents/")
                body = response.body_iterator

                async def then_save():
                    async for chunk in body:
                        yield chunk
                    await run_in_threadpool(saved, user, chroma)
                    if path == "/api/chat":
                        await run_in_threadpool(saved, "_accounts", False)  # question counts

                response.body_iterator = then_save()
        return response

    return fastapi_app
