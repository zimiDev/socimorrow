"""MemoryEngine interface with in-memory and SQLite backends.

``search`` is *lexical* retrieval (bag-of-words cosine similarity), not semantic.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from typing import Iterable, Protocol

import numpy as np

_WORD = re.compile(r"\w+", re.UNICODE)


def lexical_rank(query: str, texts: list[str], k: int) -> list[int]:
    """Indices of the k texts most similar to the query by term-count cosine.
    Texts sharing no term are omitted; ties go to the newer entry."""
    vocabulary = {w: n for n, w in enumerate(dict.fromkeys(_WORD.findall(query.lower())))}
    if not vocabulary or not texts or k <= 0:
        return []
    matrix = np.zeros((len(texts), len(vocabulary)))
    norms = np.zeros(len(texts))
    for row, text in enumerate(texts):
        counts: dict[str, int] = {}
        for word in _WORD.findall(text.lower()):
            counts[word] = counts.get(word, 0) + 1
        norms[row] = np.sqrt(sum(c * c for c in counts.values()))
        for word, count in counts.items():
            column = vocabulary.get(word)
            if column is not None:
                matrix[row, column] = count
    q = np.zeros(len(vocabulary))
    for word in _WORD.findall(query.lower()):
        q[vocabulary[word]] += 1
    denominator = norms * np.linalg.norm(q)
    scores = np.divide(matrix @ q, denominator, out=np.zeros(len(texts)), where=denominator > 0)
    order = sorted(range(len(texts)), key=lambda i: (-scores[i], -i))
    return [i for i in order[:k] if scores[i] > 0]


class MemoryEngine(Protocol):
    def add(self, key: str, tick: int, kind: str, text: str) -> None: ...
    def recent(self, key: str, limit: int = 5) -> list[dict]: ...
    def search(self, key: str, query: str, limit: int = 5) -> list[dict]: ...
    def count(self, key: str | None = None) -> int: ...
    def clear(self) -> None: ...
    def export(self) -> list[list]: ...
    def load(self, rows: Iterable[list]) -> None: ...
    def close(self) -> None: ...


class InMemoryMemory:
    def __init__(self) -> None:
        self._rows: list[list] = []
        self._by_key: dict[str, list[list]] = {}

    def add(self, key: str, tick: int, kind: str, text: str) -> None:
        row = [key, tick, kind, text]
        self._rows.append(row)
        self._by_key.setdefault(key, []).append(row)

    @staticmethod
    def _entry(row) -> dict:
        return {"tick": row[1], "kind": row[2], "text": row[3]}

    def recent(self, key: str, limit: int = 5) -> list[dict]:
        rows = self._by_key.get(key, [])
        return [self._entry(r) for r in rows[-limit:]] if limit > 0 else []

    def search(self, key: str, query: str, limit: int = 5) -> list[dict]:
        rows = self._by_key.get(key, [])
        return [self._entry(rows[i]) for i in lexical_rank(query, [r[3] for r in rows], limit)]

    def count(self, key: str | None = None) -> int:
        return len(self._rows) if key is None else len(self._by_key.get(key, []))

    def clear(self) -> None:
        self._rows.clear()
        self._by_key.clear()

    def export(self) -> list[list]:
        return [list(r) for r in self._rows]

    def load(self, rows: Iterable[list]) -> None:
        for row in rows:
            self.add(*row)

    def close(self) -> None:
        pass


class SQLiteMemory:
    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                         " key TEXT NOT NULL, tick INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL)")
        self._db.execute("CREATE INDEX IF NOT EXISTS memory_key ON memory (key, id)")
        self._db.commit()

    def _query(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def add(self, key: str, tick: int, kind: str, text: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO memory (key, tick, kind, text) VALUES (?, ?, ?, ?)",
                             (key, tick, kind, text))

    def recent(self, key: str, limit: int = 5) -> list[dict]:
        rows = self._query("SELECT tick, kind, text FROM memory WHERE key = ? ORDER BY id DESC LIMIT ?",
                           (key, max(limit, 0)))
        return [{"tick": t, "kind": k, "text": x} for t, k, x in reversed(rows)]

    def search(self, key: str, query: str, limit: int = 5) -> list[dict]:
        rows = self._query("SELECT tick, kind, text FROM memory WHERE key = ? ORDER BY id", (key,))
        return [{"tick": rows[i][0], "kind": rows[i][1], "text": rows[i][2]}
                for i in lexical_rank(query, [r[2] for r in rows], limit)]

    def count(self, key: str | None = None) -> int:
        if key is None:
            return self._query("SELECT COUNT(*) FROM memory")[0][0]
        return self._query("SELECT COUNT(*) FROM memory WHERE key = ?", (key,))[0][0]

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM memory")
            self._db.commit()

    def export(self) -> list[list]:
        return [list(r) for r in self._query("SELECT key, tick, kind, text FROM memory ORDER BY id")]

    def load(self, rows: Iterable[list]) -> None:
        with self._lock:
            self._db.executemany("INSERT INTO memory (key, tick, kind, text) VALUES (?, ?, ?, ?)", rows)
            self._db.commit()

    def commit(self) -> None:
        with self._lock:
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.commit()
            self._db.close()
