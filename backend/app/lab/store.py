"""Persistence for the lab: a small repository interface and its SQLite implementation.

A PostgreSQL store would implement :class:`Store` with its own migrations. It is
**not implemented**.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator, Protocol

from . import migrations

JSON_COLUMNS = {
    "experiments": ("config", "budget", "objectives"),
    "populations": ("spec", "stats", "snapshot"),
    "scenarios": ("parameters", "sweep"),
    "interventions": ("spec",),
    "runs": ("plan", "manifest", "summary", "usage"),
    "run_ticks": ("data",),
    "observations": ("data",),
    "tournaments": ("objectives", "result"),
    "reports": ("content",),
}


class Store(Protocol):
    """What the services need from persistence. Rows are plain dicts."""

    def insert(self, table: str, row: dict) -> None: ...
    def get(self, table: str, row_id: str) -> dict | None: ...
    def find(self, table: str, filters: dict | None = None, *, order: str = "created_at, id",
             limit: int | None = None, offset: int = 0, columns: tuple | None = None) -> list[dict]: ...
    def count(self, table: str, filters: dict | None = None) -> int: ...
    def update(self, table: str, filters: dict, fields: dict) -> int: ...
    def delete(self, table: str, filters: dict) -> int: ...
    def transaction(self) -> Any: ...
    def close(self) -> None: ...


class SQLiteStore:
    """One connection per thread, WAL, foreign keys on. Writers take ``BEGIN IMMEDIATE``."""

    def __init__(self, path: str, migrations_dir=migrations.DIRECTORY) -> None:
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._local = threading.local()
        self._connections: dict[sqlite3.Connection, threading.Thread] = {}
        self._lock = threading.Lock()
        self._closed = False
        conn = self.connection()
        conn.execute("PRAGMA journal_mode=WAL")
        migrations.migrate(conn, migrations_dir)
        self._columns = {
            row[0]: {c[1] for c in conn.execute(f'PRAGMA table_info("{row[0]}")')}
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def connection(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("store is closed")
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None,
                                   check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
            self._local.depth = 0
            with self._lock:
                # The threaded dev server uses a new thread per client; do not keep
                # one open database handle for every thread that has ever existed.
                for old, owner in list(self._connections.items()):
                    if not owner.is_alive():
                        old.close()
                        del self._connections[old]
                self._connections[conn] = threading.current_thread()
        return conn

    def close_thread(self) -> None:
        """Release the calling thread's connection."""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            with self._lock:
                self._connections.pop(conn, None)
            conn.close()
            self._local.conn = None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for conn in self._connections:
                conn.close()
            self._connections.clear()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Nested uses join the outer transaction."""
        conn = self.connection()
        if self._local.depth:
            yield
            return
        conn.execute("BEGIN IMMEDIATE")
        self._local.depth = 1
        try:
            yield
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            self._local.depth = 0

    # Identifiers cannot be bound as parameters, so SQL is built only from the schema's own
    # names: each caller-supplied one is looked up and the stored string is returned.
    def _check(self, table: str, columns=()) -> tuple[str, list[str]]:
        known = next((name for name in self._columns if name == table), None)
        names = {name: name for name in self._columns.get(known, ())}
        if known is None or not set(columns) <= names.keys():
            raise ValueError(f"unknown table or column: {table} {sorted(columns)}")
        return known, [names[column] for column in columns]

    def _where(self, table: str, filters: dict | None) -> tuple[str, list]:
        filters = filters or {}
        _, columns = self._check(table, filters)
        clauses, params = [], []
        for column, value in zip(columns, filters.values()):
            if isinstance(value, (list, tuple, set)):
                marks = ",".join("?" * len(value))
                clauses.append(f"{column} IN ({marks})")
                params.extend(value)
            else:
                clauses.append(f"{column} = ?")
                params.append(value)
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), params

    def _encode(self, table: str, row: dict) -> list:
        encoded = JSON_COLUMNS.get(table, ())
        return [json.dumps(v, ensure_ascii=False, allow_nan=False)
                if k in encoded and v is not None else v for k, v in row.items()]

    def _decode(self, table: str, row: sqlite3.Row) -> dict:
        data = dict(row)
        for column in JSON_COLUMNS.get(table, ()):
            if data.get(column) is not None:
                data[column] = json.loads(data[column])
        return data

    def insert(self, table: str, row: dict, *, replace: bool = False) -> None:
        table, columns = self._check(table, row)
        verb = "INSERT OR REPLACE" if replace else "INSERT"
        self.connection().execute(
            f"{verb} INTO {table} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})",
            self._encode(table, row))

    def get(self, table: str, row_id: str) -> dict | None:
        rows = self.find(table, {"id": row_id}, order="id")
        return rows[0] if rows else None

    def find(self, table: str, filters: dict | None = None, *, order: str = "created_at, id",
             limit: int | None = None, offset: int = 0, columns: tuple | None = None) -> list[dict]:
        where, params = self._where(table, filters)
        parts = [part.split() for part in order.split(",")]
        table, ordered = self._check(table, [part[0] for part in parts])
        if any(part[1:] not in ([], ["DESC"]) for part in parts):
            raise ValueError("invalid order")
        by = ", ".join(name + (" DESC" if part[1:] else "") for name, part in zip(ordered, parts))
        _, selected = self._check(table, columns or ())
        sql = f"SELECT {','.join(selected) if selected else '*'} FROM {table}{where} ORDER BY {by}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [limit, offset]
        return [self._decode(table, row) for row in self.connection().execute(sql, params)]

    def count(self, table: str, filters: dict | None = None) -> int:
        where, params = self._where(table, filters)
        table, _ = self._check(table)
        return self.connection().execute(f"SELECT COUNT(*) FROM {table}{where}", params).fetchone()[0]

    def child_counts(self, column: str, ids: list, tables: tuple) -> dict[str, dict[str, int]]:
        """``{id: {table: rows with column = id}}`` in one query."""
        counts = {key: dict.fromkeys(tables, 0) for key in ids}
        if not counts:
            return counts
        queries, params = [], []
        for requested in tables:
            table, (key,) = self._check(requested, (column,))
            where, values = self._where(table, {column: list(counts)})
            queries.append(f"SELECT '{table}', {key}, COUNT(*) FROM {table}{where} GROUP BY {key}")
            params += values
        for table, key, number in self.connection().execute(" UNION ALL ".join(queries), params):
            counts[key][table] = number
        return counts

    def update(self, table: str, filters: dict, fields: dict) -> int:
        table, columns = self._check(table, fields)
        where, params = self._where(table, filters)
        assignments = ",".join(f"{column} = ?" for column in columns)
        return self.connection().execute(
            f"UPDATE {table} SET {assignments}{where}",
            self._encode(table, fields) + params).rowcount

    def delete(self, table: str, filters: dict) -> int:
        where, params = self._where(table, filters)
        table, _ = self._check(table)
        if not where:
            raise ValueError("refusing to delete without a filter")
        return self.connection().execute(f"DELETE FROM {table}{where}", params).rowcount
