import json
import sqlite3
import uuid
from pathlib import Path

import pytest

from hosted.storage import Conflict, Storage


def _make_live(live: Path, rows: list[str], chroma_note: str = "v") -> None:
    """Stand-in for a user's working folder: an SQLite file and a Chroma folder."""
    live.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(live / "privaterag.sqlite")
    conn.execute("CREATE TABLE IF NOT EXISTS t (x TEXT)")
    conn.execute("DELETE FROM t")
    conn.executemany("INSERT INTO t VALUES (?)", [(r,) for r in rows])
    conn.commit()
    conn.close()
    (live / "chroma").mkdir(exist_ok=True)
    (live / "chroma" / "index.bin").write_text(chroma_note)


def _rows(live: Path) -> list[str]:
    conn = sqlite3.connect(live / "privaterag.sqlite")
    rows = [r[0] for r in conn.execute("SELECT x FROM t ORDER BY x")]
    conn.close()
    return rows


@pytest.fixture
def user() -> str:
    return str(uuid.uuid4())


def test_a_saved_version_is_what_a_new_container_opens(tmp_path, user):
    vol = Storage(tmp_path / "volume", tmp_path / "live-a")
    live = vol.open_live(user)
    _make_live(live, ["hello"], "chroma-1")
    vol.save(user, chroma=True)

    fresh = Storage(tmp_path / "volume", tmp_path / "live-b").open_live(user)  # new container
    assert _rows(fresh) == ["hello"]
    assert (fresh / "chroma" / "index.bin").read_text() == "chroma-1"


def test_a_chat_save_copies_only_sqlite_and_keeps_the_chroma_version(tmp_path, user):
    vol = Storage(tmp_path / "volume", tmp_path / "live")
    live = vol.open_live(user)
    _make_live(live, ["a"], "chroma-1")
    vol.save(user, chroma=True)
    _make_live(live, ["a", "b"], "chroma-1")
    vol.save(user, chroma=False)
    pointer = json.loads((tmp_path / "volume" / "users" / user / "current.json").read_text())
    assert pointer["sqlite"].startswith("v2-") and pointer["chroma"].startswith("v1-")
    # Old versions are deleted once the pointer has moved.
    names = [p.name for p in (tmp_path / "volume" / "users" / user / "sqlite").iterdir()]
    assert names == [f"{pointer['sqlite']}.sqlite"]


@pytest.mark.parametrize("step", ["after_sqlite", "after_chroma", "after_commit"])
def test_a_kill_before_the_pointer_moves_keeps_the_last_complete_version(tmp_path, user, step):
    vol = Storage(tmp_path / "volume", tmp_path / "live-a")
    live = vol.open_live(user)
    _make_live(live, ["old"], "chroma-old")
    vol.save(user, chroma=True)
    _make_live(live, ["old", "new"], "chroma-new")

    def crash(at: str) -> None:
        if at == step:
            raise SystemExit("container killed")

    with pytest.raises(SystemExit):
        vol.save(user, chroma=True, _hook=crash)

    restarted = Storage(tmp_path / "volume", tmp_path / "live-b")
    fresh = restarted.open_live(user)
    assert _rows(fresh) == ["old"]
    assert (fresh / "chroma" / "index.bin").read_text() == "chroma-old"
    # The half-written version does not get in the way of the next save.
    _make_live(fresh, ["old", "again"], "chroma-again")
    restarted.save(user, chroma=True)
    assert _rows(Storage(tmp_path / "volume", tmp_path / "live-c").open_live(user)) == [
        "again",
        "old",
    ]


def test_a_second_writer_is_refused_instead_of_overwriting(tmp_path, user):
    first = Storage(tmp_path / "volume", tmp_path / "live-a")
    _make_live(first.open_live(user), ["a"])
    first.save(user, chroma=True)

    old = Storage(tmp_path / "volume", tmp_path / "live-old")  # e.g. the container being replaced
    new = Storage(tmp_path / "volume", tmp_path / "live-new")
    _make_live(old.open_live(user), ["a", "from-old"])
    _make_live(new.open_live(user), ["a", "from-new"])
    new.save(user, chroma=False)
    with pytest.raises(Conflict):
        old.save(user, chroma=False)
    assert _rows(Storage(tmp_path / "volume", tmp_path / "live-x").open_live(user)) == [
        "a",
        "from-new",
    ]


def test_uploads_are_stored_once_and_removed_with_their_document(tmp_path, user):
    vol = Storage(tmp_path / "volume", tmp_path / "live")
    live = vol.open_live(user)
    _make_live(live, [])
    (live / "uploads").mkdir(exist_ok=True)
    (live / "uploads" / "doc1.pdf").write_bytes(b"%PDF-1.7 data")
    vol.save(user, chroma=False)
    stored = tmp_path / "volume" / "users" / user / "files" / "doc1.pdf"
    assert stored.read_bytes() == b"%PDF-1.7 data"
    (live / "uploads" / "doc1.pdf").unlink()
    vol.save(user, chroma=True)
    assert not stored.exists()


def test_total_size_is_measured_for_the_hard_cap(tmp_path, user):
    vol = Storage(tmp_path / "volume", tmp_path / "live")
    live = vol.open_live(user)
    _make_live(live, ["x" * 1000])
    vol.save(user, chroma=True)
    assert vol.total_bytes() > 1000
