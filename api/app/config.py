"""Loads config.yaml into typed settings, with a few environment overrides for deployment."""

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

API_DIR = Path(__file__).resolve().parent.parent


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OllamaSettings(_Section):
    base_url: str
    chat_model: str
    vision_model: str
    embed_model: str
    timeout_s: float
    keep_alive: str
    num_gpu: int | None = None


class ChunkingSettings(_Section):
    strategy: Literal["fixed", "semantic", "recursive"]
    size: int
    overlap: int
    breakpoint_percentile: float
    min_chars: int
    max_chars: int


class RetrievalSettings(_Section):
    mode: Literal["vector", "hybrid", "keyword"]
    k_vector: int
    k_bm25: int
    rrf_k: int
    top_k: int
    rerank: bool
    reranker_model: str
    refusal_threshold: float | None
    neighbours: int = 0


class ChatSettings(_Section):
    memory_messages: int
    temperature: float
    seed: int
    num_ctx: int
    max_tokens: int


class WhisperSettings(_Section):
    model: str
    device: str
    compute_type: str


class PathSettings(_Section):
    data_dir: str


class LimitSettings(_Section):
    max_upload_mb: int
    max_image_mb: int
    max_audio_mb: int


class AccountSettings(_Section):
    """Accounts are for the hosted copy; the app on your own computer runs without them."""

    enabled: bool = False
    access_minutes: int = 15
    refresh_days: int = 7
    questions_per_day: int = 30
    signed_out_questions_per_day: int = 10
    signups_per_address_per_day: int = 3
    server_signups_per_day: int = 100
    server_questions_per_day: int = 300
    # Parts of the server's day (questions, sign-ups, GPU time), so that no one can use it all up:
    visitors_share: float = 0.6  # everyone without an account together
    caller_gpu_share: float = 0.5  # one account, or one address without an account
    connection_share: float = 0.8  # one connecting address; the site's proxy counts as one
    google_client_id: str = ""  # public, not a secret; empty turns Sign in with Google off
    max_documents: int = 20
    max_file_mb: int = 20
    max_account_mb: int = 50
    max_pages: int = 300  # per document
    parse_timeout_s: float = 120  # per PDF; the 129-page sample takes a few seconds
    parse_memory_mb: int = 1024  # address-space cap for the parsing child (Linux only)
    sample_dir: str | None = None  # prepared sample documents for signed-out visitors


class SetupSettings(_Section):
    id: int
    name: str
    chunking: Literal["fixed", "semantic", "best"]
    mode: Literal["vector", "hybrid", "keyword"]
    rerank: bool


class EvalSettings(_Section):
    depth: int
    setups: list[SetupSettings]
    chunk_sizes: list[tuple[int, int]]
    rerankers: list[str]
    ci_documents: list[str]
    ci_tolerance: float
    answer_model: str
    judge_model: str
    benchmark_models: list[str]
    benchmark_prompts: int
    benchmark_runs: int
    benchmark_max_tokens: int


class Settings(_Section):
    ollama: OllamaSettings
    chunking: ChunkingSettings
    retrieval: RetrievalSettings
    chat: ChatSettings
    whisper: WhisperSettings
    paths: PathSettings
    cors_origins: list[str]
    limits: LimitSettings
    eval: EvalSettings
    accounts: AccountSettings = AccountSettings()

    @property
    def data_dir(self) -> Path:
        path = Path(self.paths.data_dir)
        return path if path.is_absolute() else API_DIR / path


def load_settings(path: Path | None = None) -> Settings:
    config_path = path or Path(os.environ.get("PRAG_CONFIG", API_DIR / "config.yaml"))
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if url := os.environ.get("OLLAMA_BASE_URL"):
        raw["ollama"]["base_url"] = url
    if data_dir := os.environ.get("PRAG_DATA_DIR"):
        raw["paths"]["data_dir"] = data_dir
    if (num_gpu := os.environ.get("PRAG_NUM_GPU")) is not None:
        raw["ollama"]["num_gpu"] = int(num_gpu)
    if origins := os.environ.get("PRAG_CORS_ORIGINS"):
        raw["cors_origins"] = [o.strip() for o in origins.split(",") if o.strip()]
    return Settings.model_validate(raw)
