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


class Settings(_Section):
    ollama: OllamaSettings
    chunking: ChunkingSettings
    retrieval: RetrievalSettings
    chat: ChatSettings
    whisper: WhisperSettings
    paths: PathSettings
    cors_origins: list[str]
    limits: LimitSettings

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
