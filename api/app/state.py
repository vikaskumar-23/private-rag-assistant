"""Long-lived objects shared by all requests, built once at startup."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import db
from app.config import Settings
from app.rag.llm import OllamaClient


@dataclass
class AppState:
    settings: Settings
    ollama: Any  # OllamaClient, or a test double with the same methods
    db_path: Path

    @classmethod
    def create(cls, settings: Settings, ollama: Any = None) -> "AppState":
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        db_path = settings.data_dir / "privaterag.sqlite"
        with closing(db.connect(db_path)) as conn:
            db.init_schema(conn)
        client = ollama or OllamaClient(
            settings.ollama.base_url, settings.ollama.timeout_s, settings.ollama.keep_alive
        )
        return cls(settings=settings, ollama=client, db_path=db_path)

    def connect(self) -> sqlite3.Connection:
        return db.connect(self.db_path)
