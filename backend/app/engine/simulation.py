"""SimulationEngine: the tick loop and run lifecycle."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import platform
import threading
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable

from . import interventions as interventions_module
from .agent_runtime import AgentRuntime, RunInterrupted
from .behavior import ACTIONS, Decision, DecisionContext, RuleBehavior
from .checkpoint import CHECKPOINT_VERSION, CheckpointError, CheckpointManager
from .clock import SimulationClock
from .config import make_config
from .events import SIMULATION_KINDS, Event, EventScheduler, canonical_json
from .governor import BudgetExceeded, Limits, ResourceGovernor
from .interaction import InteractionEngine
from .memory import MemoryEngine
from .metrics import MetricsCollector, behaviour_clusters
from .population import Population
from .rng import PCG32
from .version import ENGINE_VERSION
from .world import Post, WorldState

logger = logging.getLogger(__name__)


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class RunResult:
    status: RunStatus
    ticks_completed: int
    series: list
    summary: dict
    log_hash: str
    event_count: int
    agent_steps: int
    error: str | None = None


class SimulationEngine:
    def __init__(self, population: Population | None, config: dict | None = None, *, seed: int = 0,
                 interventions: Iterable[dict] = (), governor: ResourceGovernor | Limits | dict | None = None,
                 policies: dict | None = None, memory: MemoryEngine | None = None,
                 observers: Iterable[Callable[[Event], None]] = (),
                 checkpoint_path: str | os.PathLike | None = None, checkpoint_every: int = 0,
                 event_sink: str | os.PathLike | None = None, keep_events: bool = True,
                 concurrency: int = 16, agent_timeout: float | None = 60.0,
                 on_agent_error: str = "raise", _restored: dict | None = None) -> None:
        self.config = make_config(config)
        self.seed = seed
        self.governor = governor if isinstance(governor, ResourceGovernor) else ResourceGovernor(governor)
        self.policies = {"rule": RuleBehavior(**self.config["behavior"]), **(policies or {})}
        self.memory = memory
        self.observers = list(observers)
        self.checkpoints = CheckpointManager(checkpoint_path) if checkpoint_path else None
        self.checkpoint_every = checkpoint_every
        self.event_sink = Path(event_sink) if event_sink else None
        self.keep_events = keep_events
        self.runtime = AgentRuntime(concurrency, agent_timeout, on_agent_error)
        self.interaction = InteractionEngine(self.config["feed"], self.config["influence"])
        self.metrics = MetricsCollector(self.config["metrics"])
        self.clock = SimulationClock(**self.config["clock"])
        self.events: list[Event] = []
        self.status = RunStatus.PENDING
        self.error: str | None = None
        self._pause = threading.Event()
        self._cancel = threading.Event()
        self._sink_handle = None
        self._root = PCG32(seed)

        if _restored is None:
            if population is None:
                raise ValueError("a population is required")
            self.world: WorldState = population.new_world()
            self.population_hash = population.hash
            self.scheduler = EventScheduler()
            self.interventions = [interventions_module.validate(s) for s in interventions]
            for spec in self.interventions:
                self.scheduler.schedule(spec["tick"], "intervention", spec)
            self._activation_rng = self._root.fork("activation")
            self._event_seq = 0
            self._chain = hashlib.sha256(b"socimorrow-event-log").hexdigest()
            self._agent_steps = 0
            if self.event_sink:
                self.event_sink.parent.mkdir(parents=True, exist_ok=True)
                self.event_sink.write_text("", encoding="utf-8")
        else:
            self._restore(_restored)

        missing = {a.policy for a in self.world.agents} - set(self.policies)
        if missing:
            raise ValueError(f"no policy registered for: {sorted(missing)}")

    # ---------------------------------------------------------------- control

    def pause(self) -> None:
        """Takes effect at the next tick boundary. Safe to call from any thread."""
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()

    def cancel(self) -> None:
        self._cancel.set()

    # ---------------------------------------------------------------- events

    def _emit(self, kind: str, payload: dict) -> None:
        simulated = kind in SIMULATION_KINDS
        if simulated:
            self.governor.charge("events")
        event = Event(self.clock.tick, kind, payload, 0, self._event_seq)
        line = None
        if simulated:
            self._event_seq += 1
            line = canonical_json(event.to_dict())
            self._chain = hashlib.sha256((self._chain + line).encode("utf-8")).hexdigest()
        if self.keep_events:
            self.events.append(event)
        if self._sink_handle:
            self._sink_handle.write((line or canonical_json(event.to_dict())) + "\n")
        for observer in self.observers:
            try:
                observer(event)
            except Exception:  # an observer must never break a run
                logger.exception("simulation observer failed")

    @property
    def log_hash(self) -> str:
        """Hash chain over simulation events (lifecycle events excluded)."""
        return self._chain

    # ---------------------------------------------------------------- checkpoint

    def state(self) -> dict:
        """Full engine state. Only meaningful at a tick boundary."""
        return {
            "engine_version": ENGINE_VERSION,
            "seed": self.seed,
            "config": self.config,
            "population_hash": self.population_hash,
            "interventions": self.interventions,
            "tick": self.clock.tick,
            "status": self.status.value,
            "world": self.world.to_dict(),
            "scheduler": self.scheduler.to_dict(),
            "rng": {"activation": self._activation_rng.get_state()},
            "metrics": self.metrics.to_dict(),
            "governor": self.governor.to_dict(),
            "memory": self.memory.export() if self.memory else None,
            "event_seq": self._event_seq,
            "log_chain": self._chain,
            "agent_steps": self._agent_steps,
        }

    def checkpoint(self) -> None:
        if not self.checkpoints:
            return
        if self._sink_handle:
            self._sink_handle.flush()
        self.checkpoints.save(self.state())
        self._emit("checkpoint", {"next_tick": self.clock.tick})

    def _restore(self, data: dict) -> None:
        self.world = WorldState.from_dict(data["world"])
        self.population_hash = data["population_hash"]
        self.interventions = data["interventions"]
        self.scheduler = EventScheduler.from_dict(data["scheduler"])
        self._activation_rng = PCG32.from_state(data["rng"]["activation"])
        self.clock.tick = data["tick"]
        self.metrics.restore(data["metrics"])
        self.governor.restore(data["governor"])
        self._event_seq = data["event_seq"]
        self._chain = data["log_chain"]
        self._agent_steps = data["agent_steps"]
        if data["memory"] is not None:
            if self.memory is None:
                raise CheckpointError("checkpoint contains memory; pass a memory backend to resume")
            self.memory.clear()
            self.memory.load(data["memory"])
        if self.event_sink and self.event_sink.exists():
            # Drop events written after the checkpoint so they are not duplicated.
            kept = []
            with open(self.event_sink, encoding="utf-8") as handle:
                for line in handle:
                    try:
                        if json.loads(line)["tick"] < self.clock.tick:
                            kept.append(line)
                    except ValueError:
                        break  # truncated final line after a crash
            self.event_sink.write_text("".join(kept), encoding="utf-8")

    @classmethod
    def resume_from_checkpoint(cls, path: str | os.PathLike, **kwargs) -> "SimulationEngine":
        """Rebuild an engine from a checkpoint. Policies, memory, observers, sinks and
        limits are runtime objects and must be passed again (limits default to the saved ones)."""
        data = CheckpointManager(path).load()
        if data["engine_version"] != ENGINE_VERSION:
            raise CheckpointError(f"checkpoint was written by engine {data['engine_version']}")
        kwargs.setdefault("governor", data["governor"]["limits"])
        kwargs.setdefault("checkpoint_path", path)
        return cls(None, data["config"], seed=data["seed"], _restored=data, **kwargs)

    def manifest(self) -> dict:
        llm = any(getattr(self.policies[a.policy], "is_llm", False) for a in self.world.agents)
        return {
            "engine_version": ENGINE_VERSION,
            "checkpoint_version": CHECKPOINT_VERSION,
            "seed": self.seed,
            "config": self.config,
            "interventions": self.interventions,
            "population_hash": self.population_hash,
            "limits": self.governor.to_dict()["limits"],
            "python_version": platform.python_version(),
            "uses_llm": llm,
            "deterministic": not llm and all(type(p) is RuleBehavior for p in
                                             (self.policies[a.policy] for a in self.world.agents)),
        }

    # ---------------------------------------------------------------- run

    def run_sync(self) -> RunResult:
        return asyncio.run(self.run())

    async def run(self) -> RunResult:
        if self.status is not RunStatus.PENDING:
            raise RuntimeError(f"cannot run an engine in state {self.status.value}")
        self.status = RunStatus.RUNNING
        self.governor.start()
        try:
            if self.event_sink:
                self._sink_handle = open(self.event_sink, "a", encoding="utf-8")
            self.governor.check("agents", len(self.world.agents))
            self.governor.check("ticks", self.config["ticks"])
            while self.clock.tick < self.config["ticks"]:
                if self._pause.is_set() and not self._cancel.is_set():
                    await self._wait_while_paused()
                if self._cancel.is_set():
                    raise RunInterrupted()
                self.governor.check("wall_seconds")
                await self._step()
                self.clock.advance()
                if self.checkpoint_every and self.clock.tick % self.checkpoint_every == 0:
                    self.checkpoint()
                await asyncio.sleep(0)  # let other tasks run between ticks
            self.metrics.clusters = behaviour_clusters(
                self.world, self.config["metrics"]["clusters_k"], self._root.fork("kmeans"))
            self.status = RunStatus.COMPLETED
            self.checkpoint()
            self._emit("run_completed", {"ticks": self.clock.tick})
        except RunInterrupted:
            self.status = RunStatus.CANCELLED
            self._emit("run_cancelled", {"tick": self.clock.tick})
        except BudgetExceeded as exc:
            self.status = RunStatus.CANCELLED
            self.error = str(exc)
            self._emit("budget_exceeded", {"resource": exc.resource, "limit": exc.limit})
            self._emit("run_cancelled", {"tick": self.clock.tick, "reason": "budget_exceeded"})
        except asyncio.CancelledError:
            self.status = RunStatus.CANCELLED
            self._emit("run_cancelled", {"tick": self.clock.tick, "reason": "task_cancelled"})
            raise
        except Exception as exc:
            logger.exception("simulation failed at tick %s", self.clock.tick)
            self.status = RunStatus.FAILED
            self.error = f"{type(exc).__name__}: {exc}"
            self._emit("run_failed", {"tick": self.clock.tick, "error": type(exc).__name__})
        finally:
            self.governor.stop()
            if self._sink_handle:
                self._sink_handle.close()
                self._sink_handle = None
        return self.result()

    def result(self) -> RunResult:
        return RunResult(self.status, self.clock.tick, self.metrics.series, self.metrics.run_summary(),
                         self._chain, self._event_seq, self._agent_steps, self.error)

    async def _wait_while_paused(self) -> None:
        self.status = RunStatus.PAUSED
        self.governor.stop()
        self.checkpoint()
        self._emit("run_paused", {"tick": self.clock.tick})
        if self._sink_handle:
            self._sink_handle.flush()
        while self._pause.is_set() and not self._cancel.is_set():
            await asyncio.sleep(0.01)
        self.governor.start()
        if not self._cancel.is_set():
            self.status = RunStatus.RUNNING
            self._emit("run_resumed", {"tick": self.clock.tick})

    async def _step(self) -> None:
        """One tick. Agents read the state at the start of the tick (synchronous update)."""
        world, tick = self.world, self.clock.tick
        deliveries_before = world.counters["deliveries"]
        self._emit("tick_start", {"hour": self.clock.hour_of_day()})
        opinions_before = [a.opinion for a in world.agents]

        # 1. interventions
        world.boosts = [b for b in world.boosts if b["until"] > tick]
        for event in self.scheduler.pop_due(tick):
            rng = self._root.fork("intervention").fork(event.seq)
            summary = interventions_module.apply(world, event.payload, tick, rng)
            self._emit("intervention_applied", summary)

        # 2. activation
        order = list(range(len(world.agents)))
        self._activation_rng.shuffle(order)
        cfg = self.config["activation"]
        diurnal = self.clock.diurnal(cfg["diurnal_amplitude"], cfg["peak_hour"])
        active = [i for i in order
                  if self._activation_rng.random() < world.agents[i].traits["activity"] * diurnal]

        # 3. feed, influence and decision
        decide_root = self._root.fork("decide").fork(tick)
        jobs, updates = [], []
        for i in active:
            agent = world.agents[i]
            feed = self.interaction.build_feed(world, i, tick)
            opinion = self.interaction.update_opinion(
                agent.opinion, agent.traits["openness"], agent.traits["stubbornness"], feed)
            context = DecisionContext(
                tick=tick, agent_id=agent.id, group=agent.group, demographics=agent.demographics,
                traits=agent.traits, opinion=opinion, confidence=agent.confidence,
                epsilon=self.interaction.epsilon(agent.traits["openness"]),
                topic=self.config["topic"], feed=feed,
                memories=[m["text"] for m in self.memory.recent(agent.memory_key)] if self.memory else [])
            jobs.append((self.policies[agent.policy], context, decide_root.fork(i)))
            updates.append((i, feed, opinion))
        decisions = await self.runtime.execute(jobs, self.governor, self._cancel.is_set)

        # apply in activation order
        counts = {"posts": 0, "replies": 0, "endorsements": 0, "llm_calls": 0,
                  "llm_tokens": 0, "llm_cost": 0.0, "llm_latency": 0.0}
        for (i, feed, opinion), decision in zip(updates, decisions):
            self._apply(i, feed, opinion, decision, tick, counts)

        counts["reach"] = world.counters["deliveries"] - deliveries_before
        counts["active_agents"] = len(active)
        counts["opinion_change"] = sum(abs(a.opinion - b) for a, b in
                                       zip(world.agents, opinions_before)) / len(world.agents)
        row = self.metrics.collect(world, tick, counts)
        self._agent_steps += len(active)
        world.counters["activations"] += len(active)
        self._emit("tick_end", {"active": len(active), "posts": counts["posts"],
                                "replies": counts["replies"], "endorsements": counts["endorsements"],
                                "mean_opinion": row["mean_opinion"]})

    def _apply(self, i: int, feed: list, opinion: float, decision: Decision, tick: int, counts: dict) -> None:
        world = self.world
        agent = world.agents[i]
        agent.stats["activations"] += 1
        if feed:
            for item in feed:
                world.inbox[i].pop(item.post_id, None)
                world.exposures[i][item.post_id] = item.hop
            agent.stats["seen"] += len(feed)
            self._emit("post_seen", {"agent": agent.id, "posts": [item.post_id for item in feed]})
            if self.memory:
                for item in feed:
                    self.memory.add(agent.memory_key, tick, "seen", item.text)
        if opinion != agent.opinion:
            self._emit("opinion_changed", {"agent": agent.id, "from": agent.opinion, "to": opinion})
            agent.stats["opinion_change"] += abs(opinion - agent.opinion)
            agent.opinion = opinion

        # Policy output is untrusted (it may come from a language model).
        action, target = decision.action, decision.target
        visible = {item.post_id for item in feed}
        if action not in ACTIONS or (action in ("reply", "endorse") and target not in visible):
            action = "ignore"
        payload = {"agent": agent.id, "action": action}
        if decision.error:
            payload["error"] = decision.error
        if action in ("reply", "endorse"):
            payload["target"] = target
        self._emit("agent_act", payload)
        counts["llm_calls"] += decision.llm_calls
        counts["llm_tokens"] += decision.tokens
        counts["llm_cost"] += decision.cost
        counts["llm_latency"] += decision.latency

        if action == "endorse":
            self.interaction.endorse(world, i, world.posts[target])
            agent.stats["endorsements"] += 1
            world.counters["endorsements"] += 1
            counts["endorsements"] += 1
        elif action in ("post", "reply"):
            stance = decision.stance
            if stance is None or stance != stance:  # missing or NaN
                stance = agent.opinion
            post = Post(id=len(world.posts), tick=tick, author=i, stance=max(-1.0, min(1.0, float(stance))),
                        text=str(decision.text), parent=target if action == "reply" else None,
                        generated_by=decision.generated_by, influence=agent.traits["influence"])
            world.posts.append(post)
            self.interaction.publish(world, post)
            key = "posts" if action == "post" else "replies"
            agent.stats[key] += 1
            world.counters[key] += 1
            counts[key] += 1
            self._emit("post_created", {"post_id": post.id, "author": agent.id, "stance": post.stance,
                                        "parent": post.parent, "text": post.text,
                                        "generated_by": post.generated_by})
            if self.memory:
                self.memory.add(agent.memory_key, tick, action, post.text)
