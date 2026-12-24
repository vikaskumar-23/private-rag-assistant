"""Keeping each account's data on a Modal Volume without running SQLite or Chroma on it.

The app works on a local copy in `live/<user>/` (the normal data-folder layout). After a write
the copy is saved as new versions on the Volume and a small pointer file is switched last:

    users/<user>/files/<name>          uploads, written once (they never change)
    users/<user>/sqlite/v<N>-<id>.sqlite   snapshots made with SQLite's backup API
    users/<user>/chroma/v<M>-<id>/         copies of the vector index, only after process or delete
    users/<user>/current.json              {"sqlite": "v<N>-<id>", "chroma": ...}: the live versions

Every save writes under a fresh random id, so a writer that loses the race never overwrites the
winner's files.

A container killed before the pointer moves leaves the last complete version in place. A second
writer (for example the old container during a redeploy) is detected and refused, not merged.
"""

import json
import shutil
import sqlite3
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

DB = "privaterag.sqlite"


class Conflict(Exception):
    """Someone else saved this user's data since we opened it."""


def _noop(*_: object) -> None:
    pass


class Storage:
    def __init__(
        self,
        volume: Path,
        live: Path,
        commit: Callable[[], None] = _noop,
        reload: Callable[[], None] = _noop,
    ) -> None:
        self.volume, self.live = volume, live
        self.commit, self.reload = commit, reload  # Modal Volume.commit / .reload when hosted
        self._base: dict[str, dict[str, str]] = {}  # the version each user's copy started from
        self._locks: dict[str, threading.Lock] = {}

    def lock(self, user: str) -> threading.Lock:
        return self._locks.setdefault(user, threading.Lock())

    def _home(self, user: str) -> Path:
        return self.volume / "users" / user

    def _pointer(self, user: str) -> dict[str, str]:
        path = self._home(user) / "current.json"
        return json.loads(path.read_text()) if path.exists() else {"sqlite": "", "chroma": ""}

    @staticmethod
    def _next(version: str) -> str:
        number = int(version.split("-")[0][1:]) if version else 0
        return f"v{number + 1}-{uuid.uuid4().hex[:8]}"

    def open_live(self, user: str) -> Path:
        """The user's working folder, copied from the Volume's current versions if needed."""
        live = self.live / user
        if user in self._base and live.exists():
            return live
        self.reload()
        pointer = self._pointer(user)
        home = self._home(user)
        shutil.rmtree(live, ignore_errors=True)
        live.mkdir(parents=True)
        if pointer["sqlite"]:
            shutil.copy2(home / "sqlite" / f"{pointer['sqlite']}.sqlite", live / DB)
        if pointer["chroma"]:
            shutil.copytree(home / "chroma" / pointer["chroma"], live / "chroma")
        if (home / "files").exists():
            shutil.copytree(home / "files", live / "uploads")
        self._base[user] = pointer
        return live

    def forget(self, user: str) -> None:
        """Delete everything of this user on the Volume and locally (account deletion)."""
        shutil.rmtree(self._home(user), ignore_errors=True)
        shutil.rmtree(self.live / user, ignore_errors=True)
        self._base.pop(user, None)
        self.commit()

    def save(self, user: str, chroma: bool, _hook: Callable[[str], None] = _noop) -> None:
        """Save the working copy as new versions; call it with the user's lock held."""
        live, home = self.live / user, self._home(user)
        base = self._base[user]
        new = {
            "sqlite": self._next(base["sqlite"]),
            "chroma": self._next(base["chroma"]) if chroma else base["chroma"],
        }
        (home / "sqlite").mkdir(parents=True, exist_ok=True)
        if (live / DB).exists():
            target = home / "sqlite" / f"{new['sqlite']}.sqlite"
            source, copy = sqlite3.connect(live / DB), sqlite3.connect(target)
            with copy:
                source.backup(copy)  # a consistent snapshot even while the app has it open
            source.close()
            copy.close()
        _hook("after_sqlite")
        if chroma and (live / "chroma").exists():
            shutil.copytree(live / "chroma", home / "chroma" / new["chroma"])
        _hook("after_chroma")
        files = home / "files"
        files.mkdir(parents=True, exist_ok=True)
        uploads = live / "uploads"
        current = {p.name for p in uploads.iterdir() if p.is_file()} if uploads.exists() else set()
        for name in current - {p.name for p in files.iterdir()}:
            shutil.copy2(uploads / name, files / name)
        self.commit()
        _hook("after_commit")
        self.reload()
        if self._pointer(user) != base:
            raise Conflict(f"another writer saved {user} first")
        tmp = home / "current.json.tmp"
        tmp.write_text(json.dumps(new))
        tmp.replace(home / "current.json")
        self.commit()
        self._base[user] = new
        # Old versions and files of deleted documents go only after the pointer has moved.
        # This also removes versions half-written by a killed container.
        for old in (home / "sqlite").glob("v*.sqlite"):
            if old.name != f"{new['sqlite']}.sqlite":
                old.unlink()
        if chroma:
            for old in (home / "chroma").iterdir():
                if old.name != new["chroma"]:
                    shutil.rmtree(old, ignore_errors=True)
            for gone in {p.name for p in files.iterdir()} - current:
                (files / gone).unlink()
        self.commit()

    def total_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.volume.rglob("*") if p.is_file())
