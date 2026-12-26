"""ResourceGovernor: per-run budgets."""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass


class BudgetExceeded(RuntimeError):
    def __init__(self, resource: str, limit: float, requested: float) -> None:
        super().__init__(f"budget exceeded for {resource}: {requested} > {limit}")
        self.resource = resource
        self.limit = limit
        self.requested = requested


@dataclass(frozen=True)
class Limits:
    """``None`` means unlimited."""

    max_agents: int | None = 10_000
    max_ticks: int | None = 10_000
    max_events: int | None = 5_000_000
    max_wall_seconds: float | None = 3600.0
    max_llm_calls: int | None = 1_000
    max_tokens: int | None = 1_000_000
    max_cost: float | None = None


class ResourceGovernor:
    COUNTERS = ("events", "llm_calls", "tokens", "cost")

    def __init__(self, limits: Limits | dict | None = None) -> None:
        self.limits = Limits(**limits) if isinstance(limits, dict) else (limits or Limits())
        self.usage: dict[str, float] = dict.fromkeys(self.COUNTERS, 0)
        self._wall = 0.0
        self._since: float | None = None
        self._lock = threading.Lock()

    # Wall time counts only while the run is executing (not while paused).
    def start(self) -> None:
        if self._since is None:
            self._since = time.monotonic()

    def stop(self) -> None:
        if self._since is not None:
            self._wall += time.monotonic() - self._since
            self._since = None

    @property
    def wall_seconds(self) -> float:
        running = time.monotonic() - self._since if self._since is not None else 0.0
        return self._wall + running

    def check(self, resource: str, amount: float = 0) -> None:
        """Raise if using ``amount`` more (or, for agents/ticks, ``amount`` in total) is not allowed."""
        limit = getattr(self.limits, f"max_{resource}")
        if limit is None:
            return
        if resource == "wall_seconds":
            requested = self.wall_seconds + amount
        else:
            requested = self.usage.get(resource, 0) + amount
        if requested > limit:
            raise BudgetExceeded(resource, limit, requested)

    def charge(self, resource: str, amount: float = 1) -> None:
        with self._lock:
            self.check(resource, amount)
            self.usage[resource] += amount

    def record(self, resource: str, amount: float) -> None:
        """Account for spend that already happened, then raise if over the limit."""
        with self._lock:
            self.usage[resource] += amount
            self.check(resource)

    def to_dict(self) -> dict:
        return {"limits": asdict(self.limits), "usage": dict(self.usage), "wall_seconds": self.wall_seconds}

    def restore(self, data: dict) -> None:
        self.usage.update(data["usage"])
        self._wall = data["wall_seconds"]
