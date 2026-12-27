"""RunManager: executes queued simulation runs on a fixed pool of daemon threads.

One process owns a database. A paused run releases its worker: the engine
checkpoints, stops, and is rebuilt from the checkpoint on resume. Runs found
``running`` at startup are resumed from their checkpoint or marked failed.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from ..engine import (ENGINE_VERSION, Limits, ResourceGovernor, RuleBehavior, RunStatus,
                      SimulationEngine)
from ..engine.network import Network
from ..engine.population import Population, PopulationSpec
from ..engine.world import Agent
from ..providers import ProviderError, UsageLedger, build_provider
from ..utils.ids import is_valid_id
from .llm_policy import LLMPolicy, RunBudget
from .models import (OUTCOME_METRICS, SCHEMA_VERSION, TOTAL_METRICS, LabError, LabSettings,
                     new_id, now)
from .store import SQLiteStore

logger = logging.getLogger("socimorrow.lab.runs")

ACTIVE = ("queued", "running")
TERMINAL = ("completed", "cancelled", "failed")


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, text=True,
                             capture_output=True, timeout=5, check=True)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def load_population(row: dict) -> Population:
    """Rebuild the population from its stored snapshot (never regenerated)."""
    snapshot = row["snapshot"]
    population = Population(
        PopulationSpec.from_dict(snapshot["spec"]), snapshot["seed"],
        [Agent.from_dict(a) for a in snapshot["agents"]], Network.from_dict(snapshot["network"]))
    if population.hash != row["hash"]:
        raise LabError("population snapshot does not match its hash", 409)
    return population


def final_outcomes(summary: dict) -> dict:
    """The comparable per-run values (see ``OUTCOME_METRICS``)."""
    final, totals = summary.get("final", {}), summary.get("totals", {})
    values = {}
    for name in OUTCOME_METRICS:
        if name == "time_to_consensus":
            values[name] = summary.get(name)
        elif name in TOTAL_METRICS:
            values[name] = totals.get(name)
        else:
            values[name] = final.get(name)
    return values


OFFLINE_LLM_MESSAGE = ("LLM agents need a configured provider; the offline provider only "
                       "produces placeholders")


class RunManager:
    def __init__(self, store: SQLiteStore, settings: LabSettings, provider_factory=build_provider,
                 on_change=lambda experiment_id: None) -> None:
        self.store = store
        self.settings = settings
        self.provider_factory = provider_factory
        self.on_change = on_change
        self.data_dir = Path(store.path).parent
        self.tick_hook = None  # optional callable(run_id, tick), used to observe progress
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._engines: dict[str, SimulationEngine] = {}
        self._intents: dict[str, str] = {}
        self._stopping = threading.Event()
        self.draining = False  # graceful shutdown: checkpoint, keep the run for the next start
        self._threads: list[threading.Thread] = []
        self._commit = git_commit()

    def checkpoint_path(self, run_id: str) -> Path:
        return self.data_dir / "checkpoints" / f"{self._safe(run_id)}.json"

    def events_path(self, run_id: str) -> Path:
        return self.data_dir / "events" / f"{self._safe(run_id)}.jsonl"

    @staticmethod
    def _safe(run_id: str) -> str:
        if not is_valid_id("lab_run", run_id):
            raise LabError("Invalid run id")
        return run_id

    def remove_files(self, run_id: str) -> None:
        for path in (self.checkpoint_path(run_id), self.events_path(run_id)):
            path.unlink(missing_ok=True)

    # ---------------------------------------------------------------- pool

    def submit(self, run_id: str) -> None:
        with self._lock:
            if self._stopping.is_set():
                return
            if not self._threads:
                for n in range(max(1, self.settings.max_concurrent_runs)):
                    thread = threading.Thread(target=self._worker, daemon=True, name=f"lab-run-{n}")
                    thread.start()
                    self._threads.append(thread)
        self._queue.put(run_id)

    def _worker(self) -> None:
        while (run_id := self._queue.get()) is not None:
            if self._stopping.is_set():
                continue
            try:
                self._execute(run_id)
            except Exception as error:
                logger.exception("run %s crashed", run_id)
                self._finish_failed(run_id, f"run could not be executed ({type(error).__name__})")

    def stop(self, timeout: float = 30.0) -> None:
        """Interrupt everything without recording an outcome, as a crash would."""
        with self._lock:
            self._stopping.set()
            for engine in self._engines.values():
                engine.cancel()
            threads = list(self._threads)
        for _ in threads:
            self._queue.put(None)
        for thread in threads:
            thread.join(timeout)

    def shutdown(self, timeout: float = 20.0) -> bool:
        """Checkpoint active runs at their next tick boundary and stop the workers.

        The runs stay ``running`` or ``queued`` in the database, so ``recover``
        resumes them. A tick still unfinished after most of ``timeout`` is
        interrupted; that run resumes from its last periodic checkpoint.
        Returns False if a worker did not finish in time.
        """
        deadline = time.monotonic() + timeout
        with self._lock:
            self.draining = True
            self._stopping.set()
            for engine in self._engines.values():
                engine.pause()
            threads = list(self._threads)
        for _ in threads:
            self._queue.put(None)
        for thread in threads:
            thread.join(max(0.0, deadline - timeout * 0.25 - time.monotonic()))
        if any(thread.is_alive() for thread in threads):
            with self._lock:
                logger.warning("shutdown: interrupting runs that did not reach a tick boundary")
                for engine in self._engines.values():
                    engine.cancel()
            for thread in threads:
                thread.join(max(0.0, deadline - time.monotonic()))
        return not any(thread.is_alive() for thread in threads)

    def recover(self) -> dict:
        """Call once at startup, before anything is submitted."""
        resumed, failed = [], []
        for run in self.store.find("runs", {"status": ["running", "queued"]},
                                   columns=("id", "status", "experiment_id")):
            if run["status"] == "running" and not self.checkpoint_path(run["id"]).is_file():
                self._finish_failed(run["id"], "interrupted before the first checkpoint")
                failed.append(run["id"])
                continue
            self.store.update("runs", {"id": run["id"]}, {"status": "queued", "updated_at": now()})
            resumed.append(run["id"])
        if resumed or failed:
            logger.info("recovery: %d run(s) requeued, %d failed", len(resumed), len(failed))
        for run_id in resumed:
            self.submit(run_id)
        return {"requeued": resumed, "failed": failed}

    # ---------------------------------------------------------------- control

    def _run_row(self, run_id: str) -> dict:
        run = self.store.get("runs", run_id)
        if run is None:
            raise LabError("Run not found", 404)
        return run

    def pause(self, run_id: str) -> None:
        with self._lock:
            run = self._run_row(run_id)
            if run["status"] == "queued":
                self._set_status(run, "paused")
            elif run["status"] == "running":
                if self._intents.get(run_id) != "cancel":
                    self._intents[run_id] = "pause"
                    if engine := self._engines.get(run_id):
                        engine.pause()
            elif run["status"] != "paused":
                raise LabError(f"cannot pause a {run['status']} run", 409)

    def resume(self, run_id: str) -> None:
        with self._lock:
            if self.draining:
                raise LabError("the server is shutting down", 503)
            run = self._run_row(run_id)
            if run["status"] == "running" and self._intents.get(run_id) == "pause":
                raise LabError("the run is still pausing; try again", 409)
            if run["status"] != "paused":
                raise LabError(f"cannot resume a {run['status']} run", 409)
            self._intents.pop(run_id, None)
            self._set_status(run, "queued")
        self.submit(run_id)

    def cancel(self, run_id: str) -> None:
        with self._lock:
            run = self._run_row(run_id)
            if run["status"] in ("queued", "paused"):
                self._set_status(run, "cancelled", finished_at=now())
                self.checkpoint_path(run_id).unlink(missing_ok=True)
            elif run["status"] == "running":
                self._intents[run_id] = "cancel"
                if engine := self._engines.get(run_id):
                    engine.cancel()
            elif run["status"] != "cancelled":
                raise LabError(f"cannot cancel a {run['status']} run", 409)

    def requested(self, run_id: str) -> str | None:
        with self._lock:
            return self._intents.get(run_id)

    def _set_status(self, run: dict, status: str, **fields) -> None:
        self.store.update("runs", {"id": run["id"]},
                          {"status": status, "updated_at": now(), **fields})
        logger.info("run %s %s", run["id"], status,
                    extra={"run_id": run["id"], "experiment_id": run["experiment_id"]})
        self.on_change(run["experiment_id"])

    def _finish_failed(self, run_id: str, message: str) -> None:
        run = self.store.get("runs", run_id)
        if run and run["status"] not in TERMINAL:
            self._set_status(run, "failed", error=message, finished_at=now())

    # ---------------------------------------------------------------- execution

    def _limits(self, budget: dict) -> Limits:
        s = self.settings
        costs = [c for c in (budget.get("max_cost"), s.max_cost) if c is not None]
        return Limits(
            max_agents=s.max_agents, max_ticks=s.max_ticks,
            max_events=min(budget.get("max_events", s.max_events), s.max_events),
            max_wall_seconds=min(budget.get("max_wall_seconds", s.max_wall_seconds),
                                 s.max_wall_seconds),
            max_llm_calls=min(budget.get("max_llm_calls", s.max_llm_calls), s.max_llm_calls),
            max_tokens=min(budget.get("max_tokens", s.max_tokens), s.max_tokens),
            max_cost=min(costs) if costs else None)

    def _execute(self, run_id: str) -> None:
        # Claim atomically: a run can be queued twice after pause/resume.
        with self._lock:
            if not self.store.update("runs", {"id": run_id, "status": "queued"},
                                     {"status": "running", "updated_at": now()}):
                return
        run = self.store.get("runs", run_id)
        if not run["started_at"]:
            self.store.update("runs", {"id": run_id}, {"started_at": now()})
        plan = run["plan"]  # inputs frozen at creation: later edits cannot change a run
        population_row = self.store.get("populations", run["population_id"])
        population = load_population(population_row)
        llm = any(a.policy == "llm" for a in population.agents) or run["agent_policy"] == "llm"
        if run["agent_policy"] == "llm":
            for agent in population.agents:
                agent.policy = "llm"
        governor = ResourceGovernor(self._limits(plan["budget"]))
        policies, ledger, policy, provider = {}, UsageLedger(), None, None
        if llm:
            try:
                provider = self.provider_factory(ledger=ledger, budget=RunBudget(governor))
            except ProviderError as error:
                self._finish_failed(run_id, f"provider not available: {error}")
                return
            if provider.name == "offline":
                self._finish_failed(run_id, OFFLINE_LLM_MESSAGE)
                return
            policy = LLMPolicy(provider, governor, RuleBehavior(**plan["config"]["behavior"]))
            policies["llm"] = policy

        holder: dict = {}

        def observe(event) -> None:
            engine = holder["engine"]
            if event.kind == "tick_end":
                row = engine.metrics.series[-1]
                with self.store.transaction():
                    self.store.insert("run_ticks", {"run_id": run_id, "tick": row["tick"],
                                                    "data": row}, replace=True)
                    self.store.update("runs", {"id": run_id},
                                      {"tick": row["tick"] + 1, "updated_at": now()})
                if self.tick_hook:
                    self.tick_hook(run_id, row["tick"])
            elif event.kind == "run_paused":
                engine.cancel()  # checkpoint is written; free the worker

        options = dict(policies=policies, observers=[observe], keep_events=False,
                       event_sink=self.events_path(run_id),
                       checkpoint_every=self.settings.checkpoint_every)
        checkpoint = self.checkpoint_path(run_id)
        if checkpoint.is_file():
            engine = SimulationEngine.resume_from_checkpoint(checkpoint, governor=governor, **options)
        else:
            engine = SimulationEngine(
                population, plan["config"], seed=run["seed"], interventions=plan["interventions"],
                governor=governor, checkpoint_path=checkpoint, **options)
        holder["engine"] = engine
        logger.info("run %s %s", run_id, "resumed from checkpoint" if checkpoint.is_file() else "started",
                    extra={"run_id": run_id, "experiment_id": run["experiment_id"]})
        with self._lock:
            self._engines[run_id] = engine
            intent = self._intents.get(run_id)
            if intent == "cancel" or (self._stopping.is_set() and not self.draining):
                engine.cancel()
            elif intent == "pause" or self.draining:
                engine.pause()
        try:
            result = engine.run_sync()
        finally:
            with self._lock:
                self._engines.pop(run_id, None)
                intent = self._intents.get(run_id)
        # A pause or cancel the user asked for is still recorded during a graceful shutdown.
        if (self._stopping.is_set() and result.status is not RunStatus.COMPLETED
                and not (self.draining and intent in ("pause", "cancel"))):
            if self.draining and not llm and not checkpoint.is_file():
                # Interrupted before any checkpoint: a rule run is deterministic, start it over.
                self.events_path(run_id).unlink(missing_ok=True)
                self.store.update("runs", {"id": run_id}, {"status": "queued", "updated_at": now()})
            logger.info("run %s kept for the next start", run_id,
                        extra={"run_id": run_id, "experiment_id": run["experiment_id"]})
            return  # recovered at the next start

        with self._lock:
            # Read again: a cancel may have arrived since the engine stopped.
            intent = self._intents.pop(run_id, None)
            if result.status is RunStatus.COMPLETED:
                self._store_result(run, engine, result, population_row, provider, ledger, policy, governor)
                checkpoint.unlink(missing_ok=True)
            elif result.status is RunStatus.CANCELLED and intent == "pause" and not result.error:
                self._set_status(run, "paused", tick=result.ticks_completed)
            elif result.status is RunStatus.CANCELLED:
                self._set_status(run, "cancelled", error=result.error, finished_at=now(),
                                 log_hash=result.log_hash)
                checkpoint.unlink(missing_ok=True)
            else:
                logger.error("run %s failed: %s", run_id, result.error)
                kind = (result.error or "error").split(":")[0]
                self._set_status(run, "failed", error=f"simulation failed ({kind})",
                                 finished_at=now())

    def _store_result(self, run, engine, result, population_row, provider, ledger, policy, governor) -> None:
        manifest = engine.manifest()
        manifest.update({
            "schema_version": SCHEMA_VERSION, "run_id": run["id"],
            "experiment_id": run["experiment_id"], "scenario_id": run["scenario_id"],
            "replicate": run["replicate"], "population_hash": population_row["hash"],
            "population_id": population_row["id"], "population_seed": population_row["seed"],
            "scenario_hash": run["scenario_hash"], "conditions_hash": run["conditions_hash"],
            "experiment_version": run["plan"]["experiment_version"],
            "agent_policy": run["agent_policy"], "git_commit": self._commit,
            "created_at": now(), "log_hash": result.log_hash, "event_count": result.event_count,
            "provider": provider.name if provider else None,
            "model": provider.model if provider else None,
        })
        if policy is not None:
            manifest.update(uses_llm=True, deterministic=False)
        usage = {**ledger.aggregate(), "wall_seconds": governor.wall_seconds,
                 "fallbacks": policy.fallbacks if policy else {}}
        summary = result.summary
        outcomes = final_outcomes(summary)
        created = now()
        with self.store.transaction():
            for table in ("run_ticks", "metrics", "observations"):
                self.store.delete(table, {"run_id": run["id"]})
            for row in result.series:
                self.store.insert("run_ticks", {"run_id": run["id"], "tick": row["tick"], "data": row})
            for name, value in outcomes.items():
                self.store.insert("metrics", {
                    "id": new_id("metric"), "run_id": run["id"], "name": name, "value": value,
                    "tick": result.ticks_completed - 1, "kind": OUTCOME_METRICS[name],
                    "created_at": created, "schema_version": SCHEMA_VERSION})
            observations = [("run_completed", {
                "ticks": result.ticks_completed, "events": result.event_count,
                "log_hash": result.log_hash, "agent_steps": result.agent_steps,
                "seed": run["seed"]})]
            observations += [("intervention_scheduled", spec) for spec in run["plan"]["interventions"]]
            for kind, data in observations:
                self.store.insert("observations", {
                    "id": new_id("observation"), "run_id": run["id"], "kind": kind,
                    "data": json.loads(json.dumps(data)), "created_at": created,
                    "schema_version": SCHEMA_VERSION})
            self._set_status(run, "completed", tick=result.ticks_completed, manifest=manifest,
                             summary=summary, usage=usage, log_hash=result.log_hash,
                             finished_at=now(), error=None)

    # ---------------------------------------------------------------- events

    def read_events(self, run_id: str, cursor: int, limit: int) -> dict:
        """Events from the byte offset ``cursor``. Only complete lines are returned."""
        path = self.events_path(run_id)
        events, reset = [], False
        try:
            with open(path, "rb") as handle:
                size = os.fstat(handle.fileno()).st_size
                if cursor:
                    # A resume rewrites the tail; a cursor that no longer sits on a
                    # line boundary restarts from the beginning.
                    if cursor <= size:
                        handle.seek(cursor - 1)
                    if cursor > size or handle.read(1) != b"\n":
                        cursor, reset = 0, True
                handle.seek(cursor)
                while len(events) < limit:
                    line = handle.readline()
                    if not line.endswith(b"\n"):
                        break
                    events.append(json.loads(line))
                    cursor += len(line)
        except FileNotFoundError:
            cursor, reset = 0, bool(cursor)
        return {"events": events, "next_cursor": cursor, "reset": reset,
                "engine_version": ENGINE_VERSION}
