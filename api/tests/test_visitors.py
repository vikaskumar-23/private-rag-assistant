import threading
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.auth.visitors import (
    ModelLock,
    QuestionLimits,
    VisitorStates,
    hash_ip,
    parse_visitor_id,
)


def test_visitor_ids_must_be_uuids_and_are_used_in_canonical_form() -> None:
    raw = "8C4C3B32-0F33-4D59-9A63-1F0D5C3E9B10"
    assert parse_visitor_id(raw) == "8c4c3b32-0f33-4d59-9a63-1f0d5c3e9b10"
    for bad in ["", "../../etc", "not-a-uuid", "8c4c3b32-0f33-4d59-9a63-1f0d5c3e9b10/../x"]:
        with pytest.raises(HTTPException) as err:
            parse_visitor_id(bad)
        assert err.value.status_code == 400


class FakeState:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.handle = (folder / "db.sqlite").open("w")  # held open like SQLite/Chroma would
        self.closed = False

    def close(self) -> None:
        self.handle.close()
        self.closed = True


def _states(tmp_path: Path, **kw) -> VisitorStates:
    return VisitorStates(tmp_path / "visitors", FakeState, **kw)


def test_each_visitor_gets_their_own_folder(tmp_path: Path) -> None:
    states = _states(tmp_path)
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    sa, fresh_a = states.get(a)
    sb, _ = states.get(b)
    assert fresh_a and sa.folder != sb.folder
    assert sa.folder.parent == tmp_path / "visitors"
    assert states.get(a) == (sa, False)


def test_new_visitors_start_from_the_prepared_sample_folder(tmp_path: Path) -> None:
    sample = tmp_path / "sample"
    sample.mkdir()
    (sample / "sample.txt").write_text("ready")
    states = _states(tmp_path, sample=sample)
    state, _ = states.get(str(uuid.uuid4()))
    assert (state.folder / "sample.txt").read_text() == "ready"


def test_the_oldest_idle_visitor_is_closed_and_deleted_when_full(tmp_path: Path) -> None:
    clock = [0.0]
    states = _states(tmp_path, max_live=2, clock=lambda: clock[0])
    ids = [str(uuid.uuid4()) for _ in range(3)]
    first, _ = states.get(ids[0])
    clock[0] = 1
    states.get(ids[1])
    clock[0] = 2
    states.get(ids[2])
    assert first.closed and not first.folder.exists()
    assert states.live() == 2


def test_idle_visitors_are_swept_after_an_hour(tmp_path: Path) -> None:
    clock = [0.0]
    states = _states(tmp_path, idle_s=3600, clock=lambda: clock[0])
    state, _ = states.get(str(uuid.uuid4()))
    clock[0] = 3601
    assert states.sweep() == 1
    assert state.closed and not state.folder.exists()


def test_question_limits_per_visitor_per_ip_and_per_day() -> None:
    clock = [0.0]
    counts: dict = {}
    limits = QuestionLimits(
        per_visitor=2, per_ip=3, per_day=4, daily_store=counts, clock=lambda: clock[0]
    )
    ip = hash_ip("203.0.113.9")
    assert "203.0.113.9" not in ip
    limits.check("v1", ip)
    limits.check("v1", ip)
    with pytest.raises(HTTPException) as err:
        limits.check("v1", ip)
    assert err.value.status_code == 429
    limits.check("v2", ip)  # a new id gets its own allowance...
    with pytest.raises(HTTPException):
        limits.check("v3", ip)  # ...but the address does not
    limits.check("v4", hash_ip("198.51.100.1"))
    with pytest.raises(HTTPException) as err:
        limits.check("v5", hash_ip("198.51.100.2"))  # the whole server's day is used up
    assert "today" in err.value.detail
    clock[0] = 3601  # an hour later the per-visitor window has passed
    assert sum(counts.values()) == 4  # the daily count lives in the shared store


def test_the_model_lock_serialises_model_calls_only() -> None:
    order: list[str] = []
    gate = threading.Event()

    class Slow:
        def chat(self, *a, **k):
            order.append("start")
            gate.wait(1)
            order.append("end")
            return "ok"

        def list_models(self):
            return ["m"]

    locked = ModelLock(Slow())
    t1 = threading.Thread(target=locked.chat)
    t2 = threading.Thread(target=locked.chat)
    t1.start()
    t2.start()
    assert locked.list_models() == ["m"]  # not a model call: never waits
    gate.set()
    t1.join()
    t2.join()
    assert order == ["start", "end", "start", "end"]


def test_a_real_app_state_releases_its_files_when_closed(tmp_path: Path, monkeypatch) -> None:
    from app.config import load_settings
    from app.state import AppState
    from tests.fakes import FakeOllama, FakeReranker, FakeTranscriber

    folder = tmp_path / "visitor"
    monkeypatch.setenv("PRAG_DATA_DIR", str(folder))
    state = AppState.create(
        load_settings(), ollama=FakeOllama(), reranker=FakeReranker(), transcriber=FakeTranscriber()
    )
    state.store.add([], [])
    state.close()
    import shutil

    shutil.rmtree(folder)  # fails on Windows if SQLite or ChromaDB still hold a file
    assert not folder.exists()
