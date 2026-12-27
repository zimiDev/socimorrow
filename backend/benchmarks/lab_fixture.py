"""The lab experiment used by several suites: 3 scenarios on one synthetic population."""

from __future__ import annotations

import time

import common  # noqa: F401  (puts backend/ on sys.path)

SCENARIOS = (
    ("Baseline", True, []),
    ("Campaign", False, [{"type": "inject_post", "tick": 6, "stance": 0.8, "text": "Synthetic campaign message",
                          "target": {"fraction": 0.3}}]),
    ("Quieter", False, [{"type": "set_activity", "tick": 12, "multiplier": 0.5, "target": {"fraction": 0.5}}]),
)
OBJECTIVES = [{"metric": "mean_opinion", "direction": "maximize", "weight": 1}]


def lab_service(db_path, **limits):
    from app.lab.models import LabSettings
    from app.lab.services import LabService

    return LabService(LabSettings(db_path=str(db_path), **limits))


def design(service, size: int, ticks: int = 48) -> str:
    workspace = service.create_workspace({"name": "bench"})
    experiment = service.create_experiment({
        "workspace_id": workspace["id"], "title": "Benchmark", "research_question": "Synthetic",
        "decision_objective": "Synthetic", "config": {"ticks": ticks}, "objectives": OBJECTIVES})
    service.create_population(experiment["id"], {"template": "general_public", "size": size, "seed": 1})
    for name, baseline, steps in SCENARIOS:
        service.create_scenario(experiment["id"], {"name": name, "baseline": baseline, "interventions": steps})
    return experiment["id"]


def wait(service, experiment_id: str, timeout: float = 900) -> list[dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = service.store.find("runs", {"experiment_id": experiment_id},
                                  columns=("id", "status", "error"))
        if rows and all(r["status"] in ("completed", "failed", "cancelled") for r in rows):
            return rows
        time.sleep(0.02)
    raise TimeoutError("runs did not finish")
