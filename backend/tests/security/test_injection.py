"""Traversal, SQL, CSV and markdown injection, deserialization and agent capabilities."""

import ast
from pathlib import Path

import pytest

from app.lab import exports, report
from app.lab.models import LabError
from lab.conftest import small_experiment

APP = Path(__file__).resolve().parents[2] / "app"


@pytest.mark.parametrize("path", [
    "/runs/..%2F..%2Fetc%2Fpasswd", "/runs/run_../../x/events", "/experiments/exp_%00/export",
    "/experiments/..%5C..%5Cx", "/reports/rep_000000000000%0A", "/evidence/run_%2e%2e"])
def test_path_like_ids_are_refused(api, path):
    assert api.raw.get("/api/lab" + path).status_code in (400, 404)


@pytest.mark.parametrize("bad", ["../../etc/passwd", "run_000000000000/../x", "", None])
def test_run_files_cannot_leave_the_data_directory(service, bad):
    for path in (service.runs.checkpoint_path, service.runs.events_path):
        with pytest.raises(LabError):
            path(bad)


def test_sql_text_is_data(api, service):
    name = "x'); DROP TABLE workspaces;--"
    created = api.post("/workspaces", {"name": name})
    assert api.get(f"/workspaces/{created['id']}")["name"] == name
    assert api.get("/experiments?status=' OR '1'='1")["total"] == 0
    for kwargs in ({"order": "name; DROP TABLE workspaces"}, {"columns": ("id FROM runs--",)}):
        with pytest.raises(ValueError):
            service.store.find("workspaces", {}, **kwargs)
    with pytest.raises(ValueError):
        service.store.find("workspaces", {"1=1 OR id": "x"})


def test_update_identifiers_are_schema_owned(api, service):
    created = api.post("/workspaces", {"name": "Original"})
    store = service.store
    hostile = "name = 'changed', description"
    with pytest.raises(ValueError):
        store.update("workspaces", {"id": created["id"]}, {hostile: "bad"})
    with pytest.raises(ValueError):
        store.update("workspaces", {"id OR 1=1": created["id"]}, {"name": "bad"})
    value = "x'); DROP TABLE workspaces;--"
    assert store.update("workspaces", {"id": created["id"]}, {"name": value}) == 1
    assert store.get("workspaces", created["id"])["name"] == value


def test_lab_5xx_does_not_expose_exception_detail(api, service, monkeypatch):
    def broken(*args, **kwargs):
        raise LabError("internal sensitive diagnostic", 503)
    monkeypatch.setattr(service, "create_workspace", broken)
    response = api.raw.post("/api/lab/workspaces", json={"name": "Test"})
    assert response.status_code == 503
    assert "internal sensitive diagnostic" not in response.get_json()["error"]


def test_export_entry_names_and_text_are_inert(api, service):
    experiment_id, _ = small_experiment(api, size=20, ticks=3)
    api.post(f"/experiments/{experiment_id}/scenarios", {"name": "../../evil\n<script>x</script>"})
    import io
    import zipfile

    archive = zipfile.ZipFile(io.BytesIO(exports.bundle(service, experiment_id)))
    assert all(".." not in n and not n.startswith("/") for n in archive.namelist())
    assert exports.csv_cell("=HYPERLINK(1)").startswith("'")


def test_export_limitations_escape_scenario_names(api, service, monkeypatch):
    experiment_id, _ = small_experiment(api, size=20, ticks=3)
    hostile = "No current results for: <img src=x onerror=alert(1)>."
    monkeypatch.setattr(exports, "LIMITATIONS", [hostile])
    import io
    import zipfile

    archive = zipfile.ZipFile(io.BytesIO(exports.bundle(service, experiment_id)))
    assert "<img" not in archive.read("limitations.md").decode().replace("\\<", "")


@pytest.mark.parametrize("text", ["~~~", "```", "<script>", "[x](javascript:alert(1))", "# title"])
def test_report_markdown_escapes_block_and_html_syntax(text):
    escaped = report._md(text)
    assert escaped != text and escaped.startswith("\\")


def test_api_answers_are_json_and_not_sniffable(api):
    response = api.raw.post("/api/lab/workspaces", json={"name": "<script>alert(1)</script>"})
    assert response.mimetype == "application/json"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_no_unsafe_deserialization_or_agent_side_effects():
    """Agents, checkpoints and model output can reach no interpreter, shell or socket."""
    banned = {"pickle", "marshal", "shelve", "yaml", "dill", "joblib"}
    for folder in ("engine", "lab", "providers", "api/lab.py"):
        target = APP / folder
        for path in [target] if target.is_file() else sorted(target.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            imports = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)
                       for a in n.names}
            imports |= {n.module.split(".")[0] for n in ast.walk(tree)
                        if isinstance(n, ast.ImportFrom) and n.module and not n.level}
            calls = {n.func.id for n in ast.walk(tree)
                     if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            assert not imports & banned, path
            assert not calls & {"eval", "exec", "__import__"}, path
            if path.name != "runs.py":  # fixed `git rev-parse HEAD` for the manifest
                assert "subprocess" not in imports, path
            if folder == "engine":
                assert not imports & {"socket", "httpx", "requests", "urllib"}, path
