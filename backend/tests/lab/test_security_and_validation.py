import subprocess
import sys
from pathlib import Path

import pytest

from app import lab
from app.config import Config
from app.lab import exports, models, templates
from app.lab.models import LabError, LabSettings

from .conftest import small_experiment

BACKEND = Path(__file__).resolve().parents[2]


def test_importing_the_engine_does_not_load_flask_or_legacy():
    code = ("import sys, app.engine\n"
            "print(sorted({m.split('.')[0] for m in sys.modules} & "
            "{'flask', 'openai', 'zep_cloud', 'camel', 'oasis'}))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True,
                         check=True)
    assert out.stdout.strip() == "[]"


def test_every_template_is_valid():
    settings = LabSettings(db_path="unused")
    for key in templates.POPULATIONS:
        models.population_spec(templates.population(key), settings)
    assert len(templates.EXPERIMENTS) == 6
    for key in templates.EXPERIMENTS:
        template = templates.experiment(key)
        assert [s["baseline"] for s in template["scenarios"]] == [True, False, False]
        for scenario in template["scenarios"]:
            for spec in scenario["interventions"]:
                models.intervention(spec)
        models.check(template["objectives"], models.objectives_schema())


@pytest.mark.parametrize("spec", [
    {"size": 0}, {"size": 10, "extra": 1}, {"size": 10_000_000}, {"size": True},
    {"size": 10, "network": {"type": "random", "p": 2}},
    {"size": 5000, "network": {"type": "random", "p": 1.0}},
    {"size": 10, "network": {"type": "small_world", "k": 100000}},
    {"size": 10, "groups": [{"name": "g", "opinion": {"type": "normal", "std": -1}}]},
    {"size": 10, "groups": [{"name": "g", "opinion": {"type": "fixed"}}]},
    {"size": 10, "groups": [{"name": "g"}, {"name": "g"}]},
    {"size": 10, "demographics": {"age": {"a": 0}}},
])
def test_bad_population_specs(spec):
    with pytest.raises(LabError):
        models.population_spec(spec, LabSettings(db_path="unused"))


@pytest.mark.parametrize("spec", [
    {"type": "nope", "tick": 1}, {"type": "shift_opinion", "tick": 1},
    {"type": "shift_opinion", "tick": -1, "delta": 0.1},
    {"type": "shift_opinion", "tick": 1, "delta": "1"},
    {"type": "inject_post", "tick": 1, "stance": 3},
    {"type": "inject_post", "tick": 1, "stance": 0, "surprise": 1},
    {"type": "set_activity", "tick": 1, "value": float("nan")},
])
def test_bad_interventions(spec):
    with pytest.raises(LabError):
        models.intervention(spec)


@pytest.mark.parametrize("values", [
    {"ticks": 10}, {"metrics.consensus_band": 0.5}, {"influence.mu": 7}, {"feed.size": 2.5},
    {"influence.repulsion": 1}, {"__class__": 1},
])
def test_controlled_or_bad_parameters(values):
    with pytest.raises(LabError):
        models.parameters(values)


@pytest.mark.parametrize("path", [
    "/workspaces/nope", "/experiments/exp_XYZ", "/experiments/ws_000000000000",
    "/runs/run_000000000000x/events", "/populations/pop_1", "/scenarios/..%2e",
    "/evidence/exp_000000000000", "/reports/report_000000000000",
])
def test_bad_ids_are_400(api, path):
    api.get(path, expect=400)


def test_unknown_ids_are_404(api):
    for path in ("/workspaces/ws_000000000000", "/experiments/exp_000000000000",
                 "/runs/run_000000000000", "/evidence/met_000000000000", "/templates/none"):
        api.get(path, expect=404)


def test_request_body_checks(api):
    api.post("/workspaces", {"name": "w", "owner": "x"}, expect=400)
    api.post("/workspaces", {"name": ""}, expect=400)
    api.post("/workspaces", {"name": 5}, expect=400)
    api.call("POST", "/workspaces", data="[1]", content_type="application/json", expect=400)
    api.call("POST", "/workspaces", data="name=x", content_type="text/plain", expect=400)
    api.post("/workspaces", {"name": "w", "description": "x" * 300_000}, expect=413)
    api.post("/providers/test", {"provider": "offline", "api_key": "x"}, expect=400)
    exp, scenario = small_experiment(api)
    api.patch(f"/experiments/{exp}", {"status": "completed"}, expect=400)
    api.patch(f"/experiments/{exp}", {"replicates": 10_000}, expect=400)
    api.patch(f"/experiments/{exp}", {"config": {"ticks": 100_000}}, expect=400)
    api.post(f"/experiments/{exp}/runs", {"replicates": 0}, expect=400)
    api.post(f"/experiments/{exp}/runs", {"scenario_ids": ["scn_000000000000"]}, expect=400)
    api.post(f"/experiments/{exp}/sweeps", {"parameters": {"ticks": [1]}}, expect=400)
    api.post(f"/experiments/{exp}/sweeps",
             {"parameters": {"influence.mu": [x / 100 for x in range(20)],
                             "feed.size": list(range(20))}}, expect=400)
    api.post(f"/experiments/{exp}/scenarios", {"name": "other", "baseline": True}, expect=409)
    api.post(f"/scenarios/{scenario}/interventions",
             {"type": "shift_opinion", "tick": 1, "delta": 0.1, "target": {"group": "nobody"}})
    api.post(f"/experiments/{exp}/runs", expect=400)  # unknown group is found at run creation
    api.get(f"/experiments/{exp}/runs?limit=100000", expect=400)
    api.get(f"/experiments/{exp}/runs?offset=-1", expect=400)


def test_crud_clone_and_delete(api):
    exp, _ = small_experiment(api)
    hypothesis = api.post(f"/experiments/{exp}/hypotheses",
                          {"statement": "s", "metric": "reach", "direction": "increase"})
    assert api.patch(f"/hypotheses/{hypothesis['id']}", {"statement": "s2"})["statement"] == "s2"
    clone = api.post(f"/experiments/{exp}/clone", {"title": "copy"})
    assert clone["cloned_from"] == exp and clone["status"] == "ready"
    assert clone["counts"]["scenarios"] == 1 and clone["counts"]["hypotheses"] == 1
    workspace = clone["workspace_id"]
    api.delete(f"/workspaces/{workspace}", expect=409)
    for experiment_id in (exp, clone["id"]):
        api.delete(f"/experiments/{experiment_id}")
    api.delete(f"/workspaces/{workspace}")
    assert api.get("/workspaces")["total"] == 0


def test_preview_and_providers(api, monkeypatch):
    preview = api.post("/populations/preview", {"template": "employees", "size": 50})
    assert preview["synthetic"] and preview["stats"]["size"] == 50
    monkeypatch.setenv("LLM_API_KEY", "sk-test-not-a-real-key-000000")
    listed = api.get("/providers")
    assert listed["active"] == "offline" and "sk-test" not in str(listed)
    assert api.post("/providers/test", {"provider": "offline"})["ok"] is True
    assert api.get("/meta")["limits"]["max_agents"] == Config.LAB_MAX_AGENTS


def test_run_creation_is_rate_limited(app, api):
    exp, _ = small_experiment(api)
    from app.utils.rate_limit import TokenBucket

    app.extensions["rate_limits"]["expensive"] = TokenBucket(1, 3600)
    api.post(f"/experiments/{exp}/runs")
    api.post(f"/experiments/{exp}/runs", expect=429)


def test_legacy_routes_answer_503_by_default(app):
    response = app.test_client().post("/api/simulation/prepare", json={})
    assert response.status_code == 503
    assert response.get_json()["error"] == "legacy pipeline disabled"
    assert "ZEP" not in " ".join(Config.validate())


def test_csv_formula_injection():
    text = exports.to_csv([{"a": "=1+1", "b": " @x", "c": -3.5, "d": "+cmd", "e": "ok"}])
    assert text.splitlines()[1] == "'=1+1,' @x,-3.5,'+cmd,ok"

@pytest.mark.parametrize("value", [
    "\u2003=1+1", "\u00a0+cmd", "\u2009-1", "\u3000@x",
    " \ttext", "\rtext", "\ntext", "\u2003\ttext", "\u00a0\r",
])
def test_csv_formula_unicode_whitespace_and_controls(value):
    assert exports.csv_cell(value) == "'" + value


@pytest.mark.parametrize("value", ["plain", " plain", "\u2003plain", "", "  ", -3.5, 0, None])
def test_csv_formula_preserves_safe_values(value):
    assert exports.csv_cell(value) == value


def test_csv_formula_unicode_header_and_cell():
    import csv
    import io

    header = "\u2003=header"
    value = "\u00a0@value"
    rows = list(csv.reader(io.StringIO(exports.to_csv([{header: value}]))))
    assert rows == [["'" + header], ["'" + value]]



def test_app_without_a_database_creates_none(app):
    assert not Path(Config.LAB_DB_PATH).exists()
    assert not lab._services.get(str(Path(Config.LAB_DB_PATH).resolve()))
