"""In-memory, thread-safe record of every provider call."""

from __future__ import annotations

import math
import threading
from dataclasses import asdict, dataclass
from typing import Optional


@dataclass(frozen=True)
class UsageRecord:
    provider: str
    model: str
    stage: str
    prompt_tokens: int
    completion_tokens: int
    cost: Optional[float]
    latency_s: float
    ok: bool
    error_type: Optional[str] = None


def _percentile(ordered: list, fraction: float) -> Optional[float]:
    """Nearest-rank percentile."""

    if not ordered:
        return None
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def _summary(records: list) -> dict:
    latencies = sorted(r.latency_s for r in records)
    unpriced = sum(1 for r in records if r.ok and r.cost is None)
    known = sum(r.cost for r in records if r.cost is not None)
    return {
        "calls": len(records),
        "errors": sum(1 for r in records if not r.ok),
        "prompt_tokens": sum(r.prompt_tokens for r in records),
        "completion_tokens": sum(r.completion_tokens for r in records),
        # None rather than an understated total when any successful call had no price.
        "cost": None if unpriced else known,
        "known_cost": known,
        "unpriced_calls": unpriced,
        "latency_p50_s": _percentile(latencies, 0.50),
        "latency_p95_s": _percentile(latencies, 0.95),
    }


class UsageLedger:
    def __init__(self):
        self._records: list[UsageRecord] = []
        self._lock = threading.Lock()

    def record(self, **fields) -> None:
        entry = UsageRecord(**fields)
        with self._lock:
            self._records.append(entry)

    def records(self) -> list[dict]:
        with self._lock:
            return [asdict(r) for r in self._records]

    def aggregate(self) -> dict:
        with self._lock:
            records = list(self._records)
        stages: dict = {}
        for record in records:
            stages.setdefault(record.stage, []).append(record)
        return {"totals": _summary(records),
                "by_stage": {stage: _summary(group) for stage, group in stages.items()}}
