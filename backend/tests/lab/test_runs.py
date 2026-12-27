"""Run lifecycle, crash recovery and the concurrency limit, through the real engine."""

import threading
import time

import pytest

from app.providers import build_provider

from app import lab
from app.api.lab import settings_from
from app.config import Config

from .conftest import Gate, small_experiment, wait_for, wait_runs


def start(api, exp, **body):
    return api.post(f"/experiments/{exp}/runs", body)["runs"]


def status(api, run_id):
    return api.get(f"/runs/{run_id}")["status"]


def reference_hash(api, exp):
    """The log hash of an uninterrupted run of the same design."""
    ids = {r["id"] for r in start(api, exp)}
    return next(r["log_hash"] for r in wait_runs(api, exp, ("completed", "cancelled", "failed", "paused"))
                if r["id"] in ids)


def test_pause_and_resume_reproduce_the_uninterrupted_run(api, service):
    exp, _ = small_experiment(api)
    gate = service.runs.tick_hook = Gate(7)
    run = start(api, exp)[0]
    assert gate.reached.wait(30)
    assert api.get(f"/runs/{run['id']}")["progress"]["tick"] == 8
    assert api.post(f"/runs/{run['id']}/pause")["requested"] == "pause"
    api.post(f"/runs/{run['id']}/resume", expect=409)  # still pausing
    gate.release.set()
    wait_for(lambda: status(api, run["id"]) == "paused")
    assert service.runs.checkpoint_path(run["id"]).is_file()
    assert api.get(f"/experiments/{exp}")["status"] == "ready"

    api.post(f"/runs/{run['id']}/resume")
    wait_for(lambda: status(api, run["id"]) == "completed")
    assert not service.runs.checkpoint_path(run["id"]).exists()
    detail = api.get(f"/runs/{run['id']}")
    assert api.get(f"/runs/{run['id']}/metrics")["total_ticks"] == 20
    events = api.get(f"/runs/{run['id']}/events?limit=2000")["events"]
    assert sum(e["kind"] == "tick_end" for e in events) == 20
    assert detail["log_hash"] == reference_hash(api, exp)


def test_cancel_running_paused_and_queued_runs(api, service):
    exp, _ = small_experiment(api)
    gate = service.runs.tick_hook = Gate(3)
    first, second, third, fourth = start(api, exp, replicates=4)
    assert gate.reached.wait(30)
    api.post(f"/experiments/{exp}/archive", expect=409)
    api.delete(f"/experiments/{exp}", expect=409)
    api.post(f"/runs/{first['id']}/cancel")
    # The other worker may already have taken the second run; the last stays queued or runs.
    api.post(f"/runs/{fourth['id']}/pause")
    api.post(f"/runs/{fourth['id']}/cancel")
    gate.release.set()
    runs = {r["id"]: r for r in wait_runs(api, exp)}
    assert runs[first["id"]]["status"] == "cancelled" and runs[first["id"]]["tick"] < 20
    assert runs[fourth["id"]]["status"] == "cancelled"
    assert runs[second["id"]]["status"] == runs[third["id"]]["status"] == "completed"
    api.post(f"/runs/{first['id']}/resume", expect=409)
    api.post(f"/runs/{second['id']}/cancel", expect=409)
    api.post("/runs/run_000000000000/cancel", expect=404)


def test_resume_experiment_requeues_paused_runs_and_archive(api, service):
    exp, _ = small_experiment(api)
    gate = service.runs.tick_hook = Gate(2)
    run = start(api, exp)[0]
    assert gate.reached.wait(30)
    api.post(f"/runs/{run['id']}/pause")
    gate.release.set()
    wait_for(lambda: status(api, run["id"]) == "paused")
    assert api.post(f"/experiments/{exp}/archive")["status"] == "archived"
    api.post(f"/experiments/{exp}/runs", expect=409)
    api.post(f"/experiments/{exp}/resume")
    wait_for(lambda: status(api, run["id"]) == "completed")
    wait_for(lambda: api.get(f"/experiments/{exp}")["status"] == "completed")


def test_crash_recovery(api, app, service):
    exp, _ = small_experiment(api)
    gate = service.runs.tick_hook = Gate(12)
    run = start(api, exp)[0]
    assert gate.reached.wait(30)
    # Interrupt the process's run threads mid-run; no outcome is recorded.
    stopper = threading.Thread(target=service.runs.stop)
    stopper.start()
    wait_for(service.runs._stopping.is_set)
    gate.release.set()
    stopper.join(30)
    assert service.store.get("runs", run["id"])["status"] == "running"
    assert service.runs.checkpoint_path(run["id"]).is_file()

    # A second run that died before its first checkpoint.
    orphan = {**service.store.get("runs", run["id"]), "id": "run_0123456789ab"}
    service.store.insert("runs", orphan)
    lab.close_service(Config.LAB_DB_PATH)

    recovered = lab.get_service(settings_from(app.config))
    assert recovered is not service
    wait_for(lambda: status(api, run["id"]) == "completed")
    failed = api.get("/runs/run_0123456789ab")
    assert failed["status"] == "failed" and "checkpoint" in failed["error"]
    assert api.get(f"/runs/{run['id']}")["log_hash"] == reference_hash(api, exp)


def test_concurrency_limit(api, service):
    exp, _ = small_experiment(api, ticks=10)
    peak = []

    def hook(run_id, tick):
        peak.append(len(service.runs._engines))
        time.sleep(0.005)

    service.runs.tick_hook = hook
    start(api, exp, replicates=6)
    assert {r["status"] for r in wait_runs(api, exp)} == {"completed"}
    assert max(peak) == service.settings.max_concurrent_runs == 2


def test_runs_use_the_design_frozen_at_creation_and_become_stale(api, service):
    exp, baseline = small_experiment(api, ticks=10)
    start(api, exp)
    wait_runs(api, exp)
    assert api.get(f"/experiments/{exp}/compare")["scenarios"][0]["replicates"] == 1
    api.patch(f"/scenarios/{baseline}", {"parameters": {"influence.mu": 0.4}})
    api.get(f"/experiments/{exp}/compare", expect=409)
    api.delete(f"/scenarios/{baseline}", expect=409)


def test_wall_time_budget_cancels_a_run(api, service):
    exp, _ = small_experiment(api, budget={"max_events": 100})
    start(api, exp)
    run = wait_runs(api, exp)[0]
    assert run["status"] == "cancelled" and "events" in run["error"]


def _stand_in(config=None, **runtime):
    """A "configured" provider without a network: the offline one under another name."""
    provider = build_provider({"provider": "offline"}, env={}, **runtime)
    provider.name = "stand-in"
    return provider


def test_llm_runs_are_refused_while_the_provider_is_offline(api, service):
    exp, _ = small_experiment(api, size=20, ticks=4)
    message = api.post(f"/experiments/{exp}/runs", {"agent_policy": "llm"}, expect=409)
    assert "offline provider only produces placeholders" in message
    assert api.get(f"/experiments/{exp}/runs")["total"] == 0
    # A group with its own llm policy is the same request by another route
    api.post(f"/experiments/{exp}/populations",
             {"spec": {"size": 10, "groups": [{"name": "a", "policy": "llm"}]}})
    api.post(f"/experiments/{exp}/runs", expect=409)


def test_queued_llm_run_fails_if_the_provider_became_offline(api, service):
    exp, _ = small_experiment(api, size=20, ticks=4)
    # Accepted with a configured provider, executed with the offline one
    calls = []

    def changing(config=None, **runtime):
        calls.append(1)
        factory = _stand_in if len(calls) == 1 else build_provider
        return factory(config, **runtime)

    service.runs.provider_factory = changing
    start(api, exp, agent_policy="llm")
    run = wait_runs(api, exp)[0]
    assert run["status"] == "failed" and "placeholders" in run["error"]


@pytest.mark.parametrize("limit", [3, 0])
def test_llm_policy_falls_back_when_the_budget_is_spent(api, service, limit):
    service.runs.provider_factory = _stand_in
    exp, _ = small_experiment(api, size=30, ticks=6, budget={"max_llm_calls": limit})
    start(api, exp, agent_policy="llm")
    run = wait_runs(api, exp)[0]
    assert run["status"] == "completed", run["error"]
    detail = api.get(f"/runs/{run['id']}")
    assert detail["manifest"]["uses_llm"] and not detail["manifest"]["deterministic"]
    assert detail["manifest"]["provider"] == "stand-in"
    assert detail["summary"]["totals"]["llm_calls"] == limit
    assert detail["usage"]["totals"]["calls"] == limit
    assert detail["usage"]["fallbacks"]["budget"] > 0


def test_reports_never_cite_an_outdated_tournament(api):
    exp, baseline = small_experiment(api, ticks=8, replicates=2)
    api.post(f"/experiments/{exp}/scenarios", {"name": "push", "interventions": [
        {"type": "shift_opinion", "tick": 1, "delta": 0.3}]})
    start(api, exp)
    wait_runs(api, exp)
    old = api.post(f"/experiments/{exp}/tournaments", {
        "objectives": [{"metric": "mean_opinion", "direction": "maximize", "weight": 1}]})
    api.patch(f"/scenarios/{baseline}", {"parameters": {"influence.mu": 0.4}})
    start(api, exp)
    wait_runs(api, exp)
    api.post(f"/experiments/{exp}/reports", {"tournament_id": old["id"]}, expect=409)
    assert api.post(f"/experiments/{exp}/reports")["content"]["tournament"] is None


def test_event_cursor_is_safe_on_empty_or_rewritten_logs(service):
    path = service.runs.events_path("run_000000000000")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    assert service.runs.read_events("run_000000000000", 50, 10)["reset"] is True
    path.write_bytes(b'{"a": 1}\n{"a": 2}\n{"a"')
    page = service.runs.read_events("run_000000000000", 3, 10)  # not on a line boundary
    assert page["reset"] and [e["a"] for e in page["events"]] == [1, 2] and page["next_cursor"] == 18
