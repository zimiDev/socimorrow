"""The whole product flow, offline, through the HTTP API and the real engine."""

import csv
import io
import json
import zipfile

from app.lab.report import WEAK_SUPPORT

from .conftest import wait_runs


def outcomes(api, runs):
    """{(scenario, seed): (log hash, final metric values, per-tick rows)}"""
    result = {}
    for run in runs:
        data = api.get(f"/runs/{run['id']}/metrics")
        result[run["scenario_id"], run["seed"]] = (
            run["log_hash"], {m["name"]: m["value"] for m in data["final"]}, data["ticks"])
    return result


def all_evidence(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "evidence":
                yield from value
            else:
                yield from all_evidence(value)
    elif isinstance(node, list):
        for item in node:
            yield from all_evidence(item)


def test_offline_decision_flow(api):
    assert any(t["key"] == "product_launch" for t in api.get("/templates"))
    workspace = api.post("/workspaces", {"name": "Offline lab"})
    experiment = api.post("/experiments", {
        "workspace_id": workspace["id"], "template": "product_launch",
        "config": {"ticks": 24}, "replicates": 3, "base_seed": 7})
    exp = experiment["id"]
    assert experiment["status"] == "ready"
    assert experiment["counts"]["scenarios"] == 3 and experiment["counts"]["hypotheses"] == 2

    population = api.post(f"/experiments/{exp}/populations", {"template": "consumers", "size": 200})
    assert population["size"] == 200 and population["synthetic"] is True
    assert population["stats"]["size"] == 200
    assert api.get(f"/populations/{population['id']}/agents?limit=5")["total"] == 200
    scenarios = api.get(f"/experiments/{exp}/scenarios")["items"]
    baseline = scenarios[0]
    assert baseline["baseline"] and len(scenarios) == 3

    created = api.post(f"/experiments/{exp}/runs")["runs"]
    assert len(created) == 9
    runs = wait_runs(api, exp)
    assert {r["status"] for r in runs} == {"completed"}
    assert all(r["progress"] == {"tick": 24, "total": 24, "fraction": 1.0} for r in runs)
    assert api.get(f"/experiments/{exp}")["status"] == "completed"
    detail = api.get(f"/runs/{runs[0]['id']}")
    assert detail["manifest"]["deterministic"] and not detail["manifest"]["uses_llm"]
    assert detail["manifest"]["population_hash"] == population["hash"]

    # Cursor polling returns every event exactly once.
    cursor, seen = 0, []
    while True:
        page = api.get(f"/runs/{runs[0]['id']}/events?cursor={cursor}&limit=2000")
        if not page["events"]:
            break
        seen += page["events"]
        cursor = page["next_cursor"]
    assert seen[-1]["kind"] == "run_completed"
    assert sum(e["kind"] == "tick_end" for e in seen) == 24

    comparison = api.get(f"/experiments/{exp}/compare")
    assert comparison["baseline_id"] == baseline["id"] and len(comparison["scenarios"]) == 3
    for entry in comparison["scenarios"]:
        stats = entry["metrics"]["mean_opinion"]
        assert stats["n"] == 3 and stats["ci95"][0] <= stats["mean"] <= stats["ci95"][1]
        assert len(entry["dynamics"]["series"]) == 24
        assert entry["behaviour_clusters"]
        assert entry["execution"]["llm_calls"]["value"] == 0
    assert "effects_vs_baseline" in comparison["scenarios"][1]

    tournament = api.post(f"/experiments/{exp}/tournaments")
    result = tournament["result"]
    assert [s["rank"] for s in result["strategies"]] == [1, 2, 3]
    assert result["recommendation"] and all(r["evidence"] for r in result["recommendation"])
    assert all(c["evidence"] for c in result["counterarguments"])

    report = api.post(f"/experiments/{exp}/reports", {"narrative": True})
    content = report["content"]
    assert content["population"]["synthetic"] is True
    assert "not a forecast" in content["disclaimer"]
    assert content["llm_interpretation"]["kind"] == "llm_interpretation"
    assert content["llm_interpretation"]["provider"] == "offline"
    assert content["tournament"]["id"] == tournament["id"]
    for hypothesis in content["hypotheses"]:
        assert [o["outcome"] in ("supported", WEAK_SUPPORT, "not supported", "inconclusive")
                for o in hypothesis["outcomes"]] == [True]
    markdown = api.raw.get(f"/api/lab/reports/{report['id']}?format=md").get_data(as_text=True)
    assert "## Limitations" in markdown and "## Reproducibility manifest" in markdown

    cited = set(all_evidence(content)) | set(all_evidence(result))
    assert cited
    for evidence_id in cited:
        assert api.get(f"/evidence/{evidence_id}")["record"]["id"] == evidence_id

    response = api.raw.get(f"/api/lab/experiments/{exp}/export")
    assert response.status_code == 200 and response.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        names = set(archive.namelist())
        assert {"experiment.json", "scenarios.json", "hypotheses.json", "metrics.csv",
                "report.md", "limitations.md", "observations.json",
                f"populations/{population['id']}.json",
                f"tournaments/{tournament['id']}.json"} <= names
        assert sum(n.endswith("/manifest.json") for n in names) == 9
        assert sum(n.endswith("/ticks.csv") for n in names) == 9
        snapshot = json.loads(archive.read(f"populations/{population['id']}.json"))
        assert len(snapshot["snapshot"]["agents"]) == 200 and snapshot["synthetic"]
        rows = list(csv.DictReader(io.StringIO(archive.read("metrics.csv").decode())))
        assert cited & {r["metric_id"] for r in rows}

    for path in (f"/experiments/{exp}/compare?format=csv",
                 f"/tournaments/{tournament['id']}?format=csv",
                 f"/runs/{runs[0]['id']}/metrics?format=csv",
                 f"/experiments/{exp}/export?format=csv",
                 f"/experiments/{exp}/export?format=json"):
        assert api.raw.get("/api/lab" + path).status_code == 200, path

    # Re-running the same design reproduces identical event logs and metrics.
    first = outcomes(api, runs)
    again = {r["id"] for r in api.post(f"/experiments/{exp}/runs")["runs"]}
    second = outcomes(api, [r for r in wait_runs(api, exp) if r["id"] in again])
    assert second == first


def test_what_if_sweep_sensitivity_and_branching(api):
    workspace = api.post("/workspaces", {"name": "what-if"})
    exp = api.post("/experiments", {
        "workspace_id": workspace["id"], "template": "policy_research",
        "config": {"ticks": 14}, "replicates": 2})["id"]
    api.post(f"/experiments/{exp}/populations", {"template": "general_public", "size": 60})
    sweep = api.post(f"/experiments/{exp}/sweeps", {
        "parameters": {"influence.mu": [0.05, 0.4], "feed.size": [2]}, "mode": "one_at_a_time"})
    assert len(sweep["scenarios"]) == 3
    grid = api.post(f"/experiments/{exp}/sweeps", {
        "parameters": {"behavior.base_post": [0.05, 0.2], "influence.eps_max": [0.6, 0.9]}})
    assert len(grid["scenarios"]) == 4

    source = api.get(f"/experiments/{exp}/scenarios")["items"][1]
    branch = api.post(f"/scenarios/{source['id']}/branch", {
        "name": "branch", "parameters": {"influence.mu": 0.3},
        "remove_intervention_ids": [source["interventions"][0]["id"]],
        "add_interventions": [{"type": "shift_opinion", "tick": 3, "delta": 0.1}]})
    assert branch["parent_id"] == source["id"]
    assert [i["spec"]["type"] for i in branch["interventions"]] == ["inject_post", "shift_opinion"]

    base = api.get(f"/experiments/{exp}/scenarios")["items"][0]
    ids = [base["id"]] + [s["id"] for s in sweep["scenarios"]]
    api.post(f"/experiments/{exp}/runs", {"scenario_ids": ids})
    runs = wait_runs(api, exp)
    assert {r["status"] for r in runs} == {"completed"}
    assert sorted({r["seed"] for r in runs}) == [0, 1]
    assert len({r["conditions_hash"] for r in runs}) == 1  # controlled variables

    found = api.get(f"/experiments/{exp}/sensitivity?metric=mean_opinion")
    parameters = {p["parameter"]: p["effects"]["mean_opinion"] for p in found["parameters"]}
    assert set(parameters) == {"influence.mu", "feed.size"}
    assert [p["value"] for p in parameters["influence.mu"]["points"]] == [0.05, 0.15, 0.4]
    assert parameters["influence.mu"]["slope"] is not None
    assert parameters["influence.mu"]["range"] >= 0
