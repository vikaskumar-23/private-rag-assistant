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
def fake_ollama():
    from tests.fakes import FakeOllama

    return FakeOllama()


@pytest.fixture
def client(settings, fake_ollama):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.state import AppState
    from tests.fakes import FakeReranker, FakeTranscriber

    state = AppState.create(
        settings, ollama=fake_ollama, reranker=FakeReranker(), transcriber=FakeTranscriber()
    )
    with TestClient(
        create_app(state), base_url="http://localhost", headers={"X-PrivateRAG": "1"}
    ) as test_client:
        test_client.state = state  # type: ignore[attr-defined]
        yield test_client
