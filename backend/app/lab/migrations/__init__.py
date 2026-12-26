"""Forward-only SQL migrations: ``NNNN_name.sql`` files applied in order, one transaction each."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent
_NAME = re.compile(r"(\d{4})_(\w+)\.sql")


class MigrationError(RuntimeError):
    pass


def available(directory: Path = DIRECTORY) -> list[tuple[int, str, Path]]:
    found = []
    for path in sorted(Path(directory).glob("*.sql")):
        match = _NAME.fullmatch(path.name)
        if not match:
            raise MigrationError(f"bad migration file name: {path.name}")
        found.append((int(match[1]), match[2], path))
    if [v for v, _, _ in found] != list(range(1, len(found) + 1)):
        raise MigrationError("migration versions must be 0001, 0002, ... without gaps")
    return found


def _statements(sql: str):
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""
    if buffer.strip():
        raise MigrationError("incomplete SQL statement in migration")


def current_version(conn: sqlite3.Connection) -> int:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'").fetchone()
    if not exists:
        return 0
    return conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]


def migrate(conn: sqlite3.Connection, directory: Path = DIRECTORY, target: int | None = None) -> list[int]:
    """Apply pending migrations; returns the versions applied. ``conn`` must be in
    autocommit mode (``isolation_level=None``)."""
    migrations = available(directory)
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version ("
                 "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
    if current_version(conn) > len(migrations):
        raise MigrationError("database is newer than this code; downgrades are not supported")
    applied = []
    for version, name, path in migrations:
        if target is not None and version > target:
            break
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Re-read inside the write lock: another process may have applied it.
            if current_version(conn) >= version:
                conn.execute("COMMIT")
                continue
            for statement in _statements(path.read_text(encoding="utf-8")):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_version VALUES (?, ?, ?)",
                         (version, name, datetime.now(timezone.utc).isoformat()))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        applied.append(version)
    return applied
