"""Structured events and the tick-ordered scheduler."""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, field

# Events that describe simulated behaviour; only these enter the reproducibility hash.
SIMULATION_KINDS = frozenset(
    {"tick_start", "agent_act", "post_created", "post_seen", "opinion_changed",
     "intervention_applied", "tick_end"}
)
LIFECYCLE_KINDS = frozenset(
    {"checkpoint", "run_paused", "run_resumed", "run_cancelled", "run_completed",
     "run_failed", "budget_exceeded"}
)
EVENT_KINDS = SIMULATION_KINDS | LIFECYCLE_KINDS


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


@dataclass
class Event:
    tick: int
    kind: str
    payload: dict = field(default_factory=dict)
    priority: int = 0
    seq: int = 0

    def to_dict(self) -> dict:
        return {"tick": self.tick, "kind": self.kind, "payload": self.payload,
                "priority": self.priority, "seq": self.seq}

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        return cls(data["tick"], data["kind"], data["payload"], data["priority"], data["seq"])


class EventScheduler:
    """Priority queue ordered by (tick, priority, insertion sequence)."""

    def __init__(self) -> None:
        self._heap: list[tuple[int, int, int, Event]] = []
        self._next_seq = 0

    def __len__(self) -> int:
        return len(self._heap)

    def schedule(self, tick: int, kind: str, payload: dict, priority: int = 0) -> Event:
        event = Event(tick, kind, payload, priority, self._next_seq)
        self._next_seq += 1
        heapq.heappush(self._heap, (tick, priority, event.seq, event))
        return event

    def pop_due(self, tick: int) -> list[Event]:
        due = []
        while self._heap and self._heap[0][0] <= tick:
            due.append(heapq.heappop(self._heap)[3])
        return due

    def to_dict(self) -> dict:
        return {"next_seq": self._next_seq,
                "events": [item[3].to_dict() for item in sorted(self._heap, key=lambda i: i[:3])]}

    @classmethod
    def from_dict(cls, data: dict) -> "EventScheduler":
        scheduler = cls()
        scheduler._next_seq = data["next_seq"]
        for raw in data["events"]:
            event = Event.from_dict(raw)
            heapq.heappush(scheduler._heap, (event.tick, event.priority, event.seq, event))
        return scheduler
