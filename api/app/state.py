"""Long-lived objects shared by all requests, built once at startup."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app import db
from app.config import Settings


@dataclass
class AppState:
    settings: Settings
    db_path: Path

    @classmethod
    def create(cls, settings: Settings) -> "AppState":
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        db_path = settings.data_dir / "privaterag.sqlite"
        with closing(db.connect(db_path)) as conn:
            db.init_schema(conn)
        return cls(settings=settings, db_path=db_path)

    def connect(self) -> sqlite3.Connection:
        return db.connect(self.db_path)
