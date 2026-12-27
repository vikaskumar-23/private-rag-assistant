"""Adding the rows another container saved to our own SQLite file (a three-way merge)."""

import sqlite3
from contextlib import closing
from pathlib import Path

COUNTERS = {"questions", "signups", "seconds", "starts"}  # both containers' counts are added up


def merge_changes(ours: Path, base: Path, theirs: Path, deletions: bool) -> None:
    """Apply what changed from `base` to `theirs` to `ours`, which the app may have open.

    A row changed on both sides keeps our version. `deletions` says whether a row missing from
    `theirs` was deleted there."""
    with closing(sqlite3.connect(ours, timeout=30, isolation_level=None)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = OFF")  # rows arrive table by table; checked below
        conn.execute("ATTACH ? AS base", (str(base),))
        conn.execute("ATTACH ? AS theirs", (str(theirs),))
        conn.execute("BEGIN IMMEDIATE")  # closing without COMMIT undoes everything
        tables = conn.execute(
            "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        for (table,) in tables:
            if table != "chunks":  # useless without their vectors, see _merge_table
                _merge_table(conn, table, deletions)
        for orphan in conn.execute("PRAGMA main.foreign_key_check").fetchall():
            conn.execute(f"DELETE FROM main.{orphan[0]} WHERE rowid = ?", (orphan[1],))
        conn.execute("COMMIT")


def _merge_table(conn: sqlite3.Connection, table: str, deletions: bool) -> None:
    info = {
        db: {c["name"]: c for c in conn.execute(f"PRAGMA {db}.table_info({table})")}
        for db in ("main", "base", "theirs")
    }
    columns = [c for c in info["main"] if c in info["theirs"]]
    if not columns:
        return
    key = [c for c in columns if info["main"][c]["pk"]] or columns
    numbered = len(key) == 1 and info["main"][key[0]]["type"] == "INTEGER"

    def rows(db: str) -> dict[tuple, dict]:
        if not info[db]:
            return {}
        # The common version may have been saved before a column was added: it was empty then.
        fields = ", ".join(c if c in info[db] else f"NULL AS {c}" for c in columns)
        found = conn.execute(f"SELECT {fields} FROM {db}.{table}")
        return {tuple(row[c] for c in key): dict(row) for row in found}

    where = " AND ".join(f"{c} IS ?" for c in key)

    def add(row: dict) -> None:
        marks = ", ".join("?" * len(row))
        conn.execute(
            f"INSERT OR IGNORE INTO main.{table} ({', '.join(row)}) VALUES ({marks})",
            tuple(row.values()),
        )

    def change(k: tuple, row: dict) -> None:
        # Not INSERT OR REPLACE: that empties columns only we have, and removes any other row that
        # holds the same unique value.
        values = {c: v for c, v in row.items() if c not in key}
        fields = ", ".join(f"{c} = ?" for c in values)
        conn.execute(
            f"UPDATE OR IGNORE main.{table} SET {fields} WHERE {where}", (*values.values(), *k)
        )

    before, ours, theirs = rows("base"), rows("main"), rows("theirs")
    for k, row in theirs.items():
        old, mine = before.get(k), ours.get(k)
        if row == old:
            continue
        if mine and COUNTERS & mine.keys():
            for c in COUNTERS & mine.keys():
                mine[c] += max(0, row[c] - ((old and old[c]) or 0))
            change(k, mine)
        elif old is None and row != mine and (mine is None or numbered):
            if mine:  # both containers gave this number to a new message
                del row[key[0]]
            if table == "documents":
                # shortcut: their vectors are not merged, so the user has to press "Process
                # documents" again. Copy the vectors too if this ever happens often.
                row.update(status="added", pages=None)
            add(row)
        elif mine and mine == old and table != "documents":
            change(k, row)
    if deletions:
        for k, old in before.items():
            if k not in theirs and ours.get(k) == old:
                conn.execute(f"DELETE FROM main.{table} WHERE {where}", k)
