"""Keeping each account's data on a Modal Volume without running SQLite or Chroma on it.

The app works on a local copy in `live/<user>/` (the normal data-folder layout). After a write
the copy is saved as new versions on the Volume and a small pointer file is switched last:

    users/<user>/files/<name>          uploads and chat images (images/<name>)
    users/<user>/sqlite/v<N>-<id>.sqlite   snapshots made with SQLite's backup API
    users/<user>/chroma/v<M>-<id>/         copies of the vector index, only after process or delete
    users/<user>/current.json              {"sqlite": "v<N>-<id>", "chroma": ...}: the live versions
                                       and "history", the SQLite versions before them

Every save writes under a fresh random id, so a writer that loses the race never overwrites the
winner's files.

A container killed before the pointer moves leaves the last complete version in place.

During a redeploy the old and the new container work for a while on their own copies. The one that
saves second finds that the pointer has moved, adds what the other one changed to its own working
copy (hosted/merge.py) and saves again, so both sides' chats, documents and accounts are kept.
"""

import json
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from hosted.merge import merge_changes

DB = "privaterag.sqlite"
ATTEMPTS = 5


class Conflict(Exception):
    """Another container saved this user's data again at every attempt."""


def _noop(*_: object) -> None:
    pass


def _files(folder: Path) -> dict[str, int]:
    """Relative path and size of every file in the folder."""
    return {
        p.relative_to(folder).as_posix(): p.stat().st_size for p in folder.rglob("*") if p.is_file()
    }


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _number(version: str) -> int:
    return int(version.split("-")[0][1:]) if version else 0


def _next(version: str) -> str:
    return f"v{_number(version) + 1}-{uuid.uuid4().hex[:8]}"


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
        # What each user's working copy was last equal to on the Volume: the pointer and the files.
        self._base: dict[str, dict] = {}
        self._base_files: dict[str, set[str]] = {}
        # One lock for all users: Volume.reload() fails while any file on the Volume is open.
        self._lock = threading.Lock()
        self._caught_up = float("-inf")

    def _home(self, user: str) -> Path:
        return self.volume / "users" / user

    def _pointer(self, user: str) -> dict:
        path = self._home(user) / "current.json"
        return json.loads(path.read_text()) if path.exists() else {"sqlite": "", "chroma": ""}

    def _snapshot(self, user: str, pointer: dict) -> Path:
        return self._home(user) / "sqlite" / f"{pointer['sqlite']}.sqlite"

    def _base_db(self, user: str) -> Path:
        """A local copy of the snapshot in _base, to see later what the other container changed."""
        return self.live / f"{user}.base.sqlite"

    def open_live(self, user: str) -> Path:
        """The user's working folder, copied from the Volume's current versions if needed."""
        live, home = self.live / user, self._home(user)
        with self._lock:
            if user in self._base and live.exists():
                return live
            self.reload()
            pointer = self._pointer(user)
            shutil.rmtree(live, ignore_errors=True)
            live.mkdir(parents=True)
            self._base_db(user).unlink(missing_ok=True)
            if pointer["sqlite"]:
                shutil.copy2(self._snapshot(user, pointer), live / DB)
                shutil.copy2(self._snapshot(user, pointer), self._base_db(user))
            if pointer["chroma"]:
                shutil.copytree(home / "chroma" / pointer["chroma"], live / "chroma")
            if (home / "files").exists():
                shutil.copytree(home / "files", live / "uploads")
            self._base[user] = pointer
            self._base_files[user] = set(_files(home / "files"))
            return live

    def forget(self, user: str) -> None:
        """Delete everything of this user on the Volume and locally (account deletion)."""
        with self._lock:
            self._drop(user)
            shutil.rmtree(self.live / user, ignore_errors=True)

    def _drop(self, user: str) -> None:
        shutil.rmtree(self._home(user), ignore_errors=True)
        self._base_db(user).unlink(missing_ok=True)
        self._base.pop(user, None)
        self.commit()

    def save(self, user: str, chroma: bool, _hook: Callable[[str], None] = _noop) -> bool:
        """Save the working copy as new versions. True if another container had saved in between
        and its changes are now in the working copy too."""
        with self._lock:
            merged = False
            for _ in range(ATTEMPTS):
                if user not in self._base:
                    return False  # the account was deleted while this save was waiting
                base = self._base[user]
                new = self._write_versions(user, chroma, _hook)
                self.commit()
                _hook("after_commit")
                self.reload()
                now = self._pointer(user)
                # shortcut: a Volume has no compare-and-swap. Two pointers written within the same
                # moment both count as saved; the loser's rows return with that container's next
                # save. A database server would be needed to rule that out.
                if now["sqlite"] == base["sqlite"]:
                    self._switch(user, new)
                    return merged
                if not now["sqlite"]:  # the other container deleted the account
                    self._drop(user)
                    return False
                chroma = chroma or now["chroma"] != base["chroma"]  # the index of our own rows
                self._merge(user, now)
                merged = True
            raise Conflict(f"could not save {user} in {ATTEMPTS} attempts")

    def _write_versions(self, user: str, chroma: bool, _hook: Callable[[str], None]) -> dict:
        live, home, base = self.live / user, self._home(user), self._base[user]
        chroma = chroma and (live / "chroma").exists()
        new = {
            "sqlite": _next(base["sqlite"]),
            "chroma": _next(base["chroma"]) if chroma else base["chroma"],
            "history": [*base.get("history", []), base["sqlite"]][-50:],
        }
        target = self._snapshot(user, new)
        target.parent.mkdir(parents=True, exist_ok=True)
        with (
            closing(sqlite3.connect(live / DB)) as source,
            closing(sqlite3.connect(target)) as copy,
        ):
            source.backup(copy)  # a consistent snapshot even while the app has it open
        _hook("after_sqlite")
        if chroma:
            shutil.copytree(live / "chroma", home / "chroma" / new["chroma"])
        _hook("after_chroma")
        saved, known = _files(home / "files"), self._base_files[user]
        for name, size in _files(live / "uploads").items():
            # The size differs if another request was still writing the file last time. A file we
            # know but that is gone from the Volume was deleted there: _merge decides about it.
            if name not in known or saved.get(name, size) != size:
                _copy(live / "uploads" / name, home / "files" / name)
        return new

    def _switch(self, user: str, new: dict) -> None:
        """Make the new versions the current ones, then remove what they replace."""
        home = self._home(user)
        tmp = home / "current.json.tmp"
        tmp.write_text(json.dumps(new))
        tmp.replace(home / "current.json")
        ours = set(_files(self.live / user / "uploads"))
        for gone in self._base_files[user] - ours:
            (home / "files" / gone).unlink(missing_ok=True)
        # Also versions half-written by a killed container. A version with the same number can
        # belong to the other container, which is about to find out that it was second.
        for old in (home / "sqlite").glob("v*.sqlite"):
            if _number(old.stem) < _number(new["sqlite"]):
                old.unlink()
        if (home / "chroma").exists():
            for old in (home / "chroma").iterdir():
                if _number(old.name) < _number(new["chroma"]):
                    shutil.rmtree(old, ignore_errors=True)
        self.commit()
        shutil.copy2(self._snapshot(user, new), self._base_db(user))
        self._base[user], self._base_files[user] = new, ours

    def _merge(self, user: str, theirs: dict) -> None:
        """Bring what the other container saved since _base into our working copy."""
        live, files = self.live / user, self._home(user) / "files"
        # If theirs was not made from our last version, rows it lacks were not deleted there.
        follows = self._base[user]["sqlite"] in theirs.get("history", [])
        their_db = self.live / f"{user}.theirs.sqlite"
        shutil.copy2(self._snapshot(user, theirs), their_db)
        merge_changes(live / DB, self._base_db(user), their_db, deletions=follows)
        their_db.replace(self._base_db(user))
        before = self._base_files[user]
        saved, ours = set(_files(files)), set(_files(live / "uploads"))
        for name in saved - ours - before:
            _copy(files / name, live / "uploads" / name)
        if follows:
            for name in (before & ours) - saved:
                (live / "uploads" / name).unlink(missing_ok=True)
        self._base[user], self._base_files[user] = theirs, saved

    def catch_up(self, user: str) -> None:
        """Read what another container saved, without saving; at most every five seconds."""
        with self._lock:
            if user not in self._base or time.monotonic() - self._caught_up < 5:
                return
            self._caught_up = time.monotonic()
            self.reload()
            now = self._pointer(user)
            if now["sqlite"] and now["sqlite"] != self._base[user]["sqlite"]:
                self._merge(user, now)

    def total_bytes(self) -> int:
        with self._lock:
            return sum(_files(self.volume).values())
