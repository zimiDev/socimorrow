"""Run control races."""

from lab.conftest import Gate, small_experiment, wait_runs


def test_cancel_arriving_while_a_run_is_pausing_is_not_lost(api, service, monkeypatch):
    experiment_id, _ = small_experiment(api, size=20, ticks=10)
    gate = Gate(2)
    service.runs.tick_hook = gate
    run_id = api.post(f"/experiments/{experiment_id}/runs")["runs"][0]["id"]
    assert gate.reached.wait(30)
    api.post(f"/runs/{run_id}/pause")
    real = service.runs._stopping.is_set

    def cancel_after_the_engine_stopped():
        with service.runs._lock:
            finished = run_id not in service.runs._engines
            pausing = service.runs._intents.get(run_id) == "pause"
        if finished and pausing:
            service.runs.cancel(run_id)
        return real()

    monkeypatch.setattr(service.runs._stopping, "is_set", cancel_after_the_engine_stopped)
    gate.release.set()
    assert wait_runs(api, experiment_id, ("cancelled", "paused"))[0]["status"] == "cancelled"
