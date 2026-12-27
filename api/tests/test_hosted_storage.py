import json
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from app import db, repo
from app.auth.store import AccountStore
from hosted.storage import DB, Storage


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


def _reopen(tmp_path, user) -> Path:
    """What a container that starts now would work on."""
    return Storage(tmp_path / "volume", tmp_path / uuid.uuid4().hex).open_live(user)


def _two_containers(tmp_path, user, start) -> tuple[Storage, Storage]:
    """The old and the new container of a redeploy, both working from the same saved version."""
    first = Storage(tmp_path / "volume", tmp_path / "live-first")
    start(first.open_live(user))
    first.save(user, chroma=user != "_accounts")
    old = Storage(tmp_path / "volume", tmp_path / "live-old")
    new = Storage(tmp_path / "volume", tmp_path / "live-new")
    old.open_live(user), new.open_live(user)
    return old, new


def test_a_second_writer_adds_to_the_first_instead_of_overwriting(tmp_path, user):
    old, new = _two_containers(tmp_path, user, lambda live: _make_live(live, ["a", "gone"]))
    _make_live(old.live / user, ["a", "from-old"])
    _make_live(new.live / user, ["a", "gone", "from-new"])
    new.save(user, chroma=False)
    old.save(user, chroma=False)
    assert _rows(_reopen(tmp_path, user)) == ["a", "from-new", "from-old"]
    # Neither writer is stuck afterwards.
    _make_live(new.live / user, ["a", "from-new", "later"])
    new.save(user, chroma=False)
    new.save(user, chroma=False)
    old.save(user, chroma=False)
    assert _rows(_reopen(tmp_path, user)) == ["a", "from-new", "from-old", "later"]


def test_saves_in_the_same_moment_do_not_look_like_deletions(tmp_path, user, monkeypatch):
    old, new = _two_containers(tmp_path, user, lambda live: _make_live(live, ["a"]))
    _make_live(old.live / user, ["a", "from-old"])
    _make_live(new.live / user, ["a", "from-new"])
    switch = new._switch

    def old_saves_first(*args):  # after the new container has checked the pointer
        monkeypatch.setattr(new, "_switch", switch)
        old.save(user, chroma=False)
        switch(*args)

    monkeypatch.setattr(new, "_switch", old_saves_first)
    new.save(user, chroma=False)
    assert _rows(_reopen(tmp_path, user)) == ["a", "from-new"]
    old.save(user, chroma=False)
    assert _rows(_reopen(tmp_path, user)) == ["a", "from-new", "from-old"]


def test_accounts_from_both_containers_of_a_redeploy_are_kept(tmp_path):
    def question(store):
        assert store.take("questions", {"server": 100}) is None

    def start(live):
        store = AccountStore(live / DB)
        store.create_user("ann@example.com", "hash")
        question(store)
        store.close()

    old, new = _two_containers(tmp_path, "_accounts", start)
    a, b = AccountStore(old.live / "_accounts" / DB), AccountStore(new.live / "_accounts" / DB)
    a.create_user("old@example.com", "hash"), b.create_user("new@example.com", "hash")
    question(a), question(a), question(b)
    a.add_gpu(10, start=True), b.add_gpu(5)
    a.bump_version(a.by_email("ann@example.com")["id"])
    old.save("_accounts", chroma=False)
    new.save("_accounts", chroma=False)  # the new container still has its connection open
    assert b.by_email("old@example.com") and b.by_email("new@example.com")
    assert b.by_email("ann@example.com")["token_version"] == 1
    old.save("_accounts", chroma=False)
    a.close(), b.close()
    saved = AccountStore(_reopen(tmp_path, "_accounts") / DB)
    assert saved.by_email("old@example.com") and saved.by_email("new@example.com")
    assert saved.count("server") == 4
    assert saved.gpu_today() == (15.0, 1)
    saved.close()


def test_counts_are_merged_when_the_common_version_lacks_a_new_column(tmp_path):
    def start(live):
        store = AccountStore(live / DB)
        store.take("questions", {"server": 100})
        store._run("ALTER TABLE usage DROP COLUMN seconds")
        store.close()

    old, new = _two_containers(tmp_path, "_accounts", start)
    a, b = AccountStore(old.live / "_accounts" / DB), AccountStore(new.live / "_accounts" / DB)
    a.add_seconds(["server"], 20), b.add_seconds(["server"], 5)
    old.save("_accounts", chroma=False)
    new.save("_accounts", chroma=False)
    assert (b.count("server"), b.count("server", "seconds")) == (1, 25)
    a.close(), b.close()


def test_an_account_made_on_the_other_container_is_found_before_the_next_save(tmp_path):
    old, new = _two_containers(tmp_path, "_accounts", lambda live: AccountStore(live / DB).close())
    a, b = AccountStore(old.live / "_accounts" / DB), AccountStore(new.live / "_accounts" / DB)
    a.create_user("ann@example.com", "hash")
    old.save("_accounts", chroma=False)
    assert b.by_email("ann@example.com") is None
    new.catch_up("_accounts")
    assert b.by_email("ann@example.com")
    a.close(), b.close()


def _user_db(live: Path) -> sqlite3.Connection:
    conn = db.connect(live / DB)
    db.init_schema(conn)
    return conn


def _document(live: Path, document_id: str, status: str = "ready") -> None:
    (live / "uploads").mkdir(exist_ok=True)
    (live / "uploads" / f"{document_id}.pdf").write_bytes(document_id.encode())
    with closing(_user_db(live)) as conn:
        repo.create_document(conn, document_id, f"{document_id}.pdf")
        repo.finish_document(conn, document_id, pages=1, status=status)
        conn.execute("INSERT INTO chunks VALUES (?, ?, 1, 0, 'text')", (document_id, document_id))


def test_chats_and_documents_of_both_containers_are_kept(tmp_path, user):
    def start(live):
        _make_live(live, [])
        with closing(_user_db(live)) as conn:
            for name in ("shared", "deleted-by-old"):
                chat = repo.create_session(conn, name)["id"]
                repo.add_message(conn, chat, "user", "text", f"first in {name}")
        _document(live, "both")
        _document(live, "deleted")

    old, new = _two_containers(tmp_path, user, start)
    with closing(_user_db(old.live / user)) as conn:
        chats = {s["title"]: s["id"] for s in repo.list_sessions(conn)}
        repo.add_message(conn, chats["shared"], "user", "text", "asked on old")
        repo.delete_session(conn, chats["deleted-by-old"])
        repo.delete_document(conn, "deleted")
    (old.live / user / "uploads" / "deleted.pdf").unlink()
    _document(old.live / user, "from-old")
    with closing(_user_db(new.live / user)) as conn:
        repo.add_message(conn, chats["shared"], "user", "text", "asked on new")
    _document(new.live / user, "from-new")
    old.save(user, chroma=True)
    new.save(user, chroma=False)

    live = _reopen(tmp_path, user)
    with closing(_user_db(live)) as conn:
        assert [s["title"] for s in repo.list_sessions(conn)] == ["shared"]
        said = {m["content"] for m in repo.list_messages(conn, chats["shared"])}
        assert said == {"first in shared", "asked on old", "asked on new"}
        # The index saved last is the new container's: it has no vectors of from-old, so that
        # document waits for "Process documents" again.
        status = {d["id"]: d["status"] for d in repo.list_documents(conn)}
        assert status == {"both": "ready", "from-new": "ready", "from-old": "added"}
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert {p.stem for p in (live / "uploads").glob("*.pdf")} == set(status)


def test_a_late_save_does_not_bring_a_deleted_account_back(tmp_path, user):
    old, new = _two_containers(tmp_path, user, lambda live: _make_live(live, ["a"]))
    new.forget(user)
    old.save(user, chroma=True)
    new.save(user, chroma=True)  # a document that was still being processed
    assert not list((tmp_path / "volume" / "users").rglob("*.sqlite"))


def test_a_file_saved_half_written_is_replaced_by_the_whole_file(tmp_path, user):
    vol = Storage(tmp_path / "volume", tmp_path / "live")
    live = vol.open_live(user)
    _make_live(live, [])
    (live / "uploads" / "images").mkdir(parents=True)
    pdf, image = live / "uploads" / "doc1.pdf", live / "uploads" / "images" / "a.png"
    pdf.write_bytes(b"%PDF")  # another request of this user is still writing it
    image.write_bytes(b"png")
    vol.save(user, chroma=False)
    pdf.write_bytes(b"%PDF-1.7 all of it")
    vol.save(user, chroma=False)
    fresh = _reopen(tmp_path, user) / "uploads"
    assert (fresh / "doc1.pdf").read_bytes() == b"%PDF-1.7 all of it"
    assert (fresh / "images" / "a.png").read_bytes() == b"png"
    image.unlink()  # its chat was deleted
    vol.save(user, chroma=False)
    assert not (_reopen(tmp_path, user) / "uploads" / "images" / "a.png").exists()


def test_one_users_save_does_not_break_anothers(tmp_path, monkeypatch):
    """Modal: Volume.reload() fails with "volume busy" while any file on the Volume is open."""
    copying = threading.Event()
    real_copy = shutil.copy2

    def slow_copy(source, target, **kwargs):
        if "volume" in str(target):
            with open(target, "wb"):
                copying.set()
                time.sleep(0.3)
            copying.clear()
        return real_copy(source, target, **kwargs)

    def reload():
        if copying.is_set():
            raise RuntimeError("volume busy")

    monkeypatch.setattr(shutil, "copy2", slow_copy)
    vol = Storage(tmp_path / "volume", tmp_path / "live", reload=reload)
    for name in ("ann", "bob"):
        _make_live(vol.open_live(name), ["a"])
    (vol.live / "ann" / "uploads").mkdir()
    (vol.live / "ann" / "uploads" / "doc1.pdf").write_bytes(b"x")
    ann = threading.Thread(target=vol.save, args=("ann", False))
    ann.start()
    assert copying.wait(2)
    vol.save("bob", False)
    vol.open_live("cat")
    ann.join()
    assert _rows(_reopen(tmp_path, "bob")) == ["a"]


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
