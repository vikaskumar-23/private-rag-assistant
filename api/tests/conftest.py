import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import db


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = db.connect(tmp_path / "test.sqlite")
    db.init_schema(connection)
    yield connection
    connection.close()


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from app.config import load_settings

    monkeypatch.setenv("PRAG_DATA_DIR", str(tmp_path / "data"))
    return load_settings()


@pytest.fixture
def client(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.state import AppState

    state = AppState.create(settings)
    with TestClient(create_app(state), headers={"X-PrivateRAG": "1"}) as test_client:
        test_client.state = state  # type: ignore[attr-defined]
        yield test_client
