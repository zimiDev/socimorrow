"""Readiness checks behind ``GET /ready``.

The endpoint is unauthenticated, so reasons name the failed check and the error
type only: no paths, settings or exception text.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .lifecycle import is_shutting_down

logger = logging.getLogger("socimorrow.health")


def _engine() -> None:
    from .engine import SimulationEngine  # noqa: F401


def _data_dir(config) -> None:
    directory = os.path.dirname(os.path.abspath(config["LAB_DB_PATH"]))
    os.makedirs(directory, exist_ok=True)
    with tempfile.TemporaryFile(dir=directory) as handle:
        handle.write(b"ok")


def _database(config) -> None:
    from . import lab
    from .api.lab import settings_from
    from .lab import migrations

    path = lab.get_service(settings_from(config)).store.path  # creates and migrates
    uri = Path(path).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
        if migrations.current_version(conn) != len(migrations.available()):
            raise migrations.MigrationError("schema is not at head")
        conn.execute("SELECT 1 FROM runs LIMIT 1")


def _frontend(config) -> None:
    dist = config.get("FRONTEND_DIST")  # set only by the server that serves the UI
    if dist and not os.path.isfile(os.path.join(dist, "index.html")):
        raise FileNotFoundError("index.html")


def readiness(config) -> list[str]:
    """Reasons the instance cannot serve requests; empty when it is ready."""
    if is_shutting_down():
        return ["shutting down"]
    reasons = []
    for label, check in (("engine", _engine), ("data directory", lambda: _data_dir(config)),
                         ("database", lambda: _database(config)),
                         ("frontend build", lambda: _frontend(config))):
        try:
            check()
        except Exception as error:
            logger.warning("readiness check '%s' failed", label, exc_info=True)
            reasons.append(f"{label}: {type(error).__name__}")
    return reasons
