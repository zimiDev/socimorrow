"""CheckpointManager: versioned JSON snapshots written atomically."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

CHECKPOINT_VERSION = 1


class CheckpointError(RuntimeError):
    pass


class CheckpointManager:
    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)

    def save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {**state, "checkpoint_version": CHECKPOINT_VERSION}
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=self.path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                # dumps uses the C encoder; dump() to a file is several times slower, same bytes.
                handle.write(json.dumps(data, ensure_ascii=False, allow_nan=False))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise CheckpointError(f"cannot read checkpoint: {exc}") from exc
        if not isinstance(data, dict) or data.get("checkpoint_version") != CHECKPOINT_VERSION:
            raise CheckpointError("unsupported checkpoint version")
        return data
