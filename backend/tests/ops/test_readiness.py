import sqlite3

from app import lifecycle
from app.config import Config


def test_ready_on_a_fresh_data_directory(app):
    response = app.test_client().get("/ready")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ready", "reasons": []}


def test_probes_need_no_login_or_trusted_host(app):
    app.config.update(ACCESS_USERNAME="op", ACCESS_PASSWORD="long-test-password")
    client = app.test_client()
    for path in ("/health", "/ready"):
        assert client.get(path, headers={"Host": "10.0.0.7"}).status_code == 200


def test_schema_newer_than_the_code_is_not_ready(app):
    client = app.test_client()
    assert client.get("/ready").status_code == 200
    with sqlite3.connect(Config.LAB_DB_PATH) as conn:
        conn.execute("INSERT INTO schema_version VALUES (999, 'future', 'now')")
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["reasons"] == ["database: MigrationError"]
    assert client.get("/health").status_code == 200  # liveness is unaffected


def test_unwritable_data_directory_is_not_ready_and_leaks_no_path(app, tmp_path):
    blocker = tmp_path / "private-name"
    blocker.write_text("a file, not a directory")
    app.config["LAB_DB_PATH"] = str(blocker / "data" / "lab.sqlite3")
    response = app.test_client().get("/ready")
    assert response.status_code == 503
    reasons = response.get_json()["reasons"]
    assert any(reason.startswith("data directory:") for reason in reasons)
    assert "private-name" not in response.get_data(as_text=True)


def test_missing_frontend_build_is_not_ready_when_serving_the_ui(app, tmp_path):
    app.config["FRONTEND_DIST"] = str(tmp_path)
    client = app.test_client()
    assert client.get("/ready").get_json()["reasons"] == ["frontend build: FileNotFoundError"]
    (tmp_path / "index.html").write_text("<!doctype html>")
    assert client.get("/ready").status_code == 200


def test_draining_is_not_ready_and_accepts_no_runs(app):
    client = app.test_client()
    workspace = client.post("/api/lab/workspaces", json={"name": "w"}).get_json()["data"]
    experiment = client.post("/api/lab/experiments", json={
        "workspace_id": workspace["id"], "template": "product_launch"}).get_json()["data"]
    lifecycle._shutting_down.set()
    assert client.get("/ready").get_json()["reasons"] == ["shutting down"]
    response = client.post(f"/api/lab/experiments/{experiment['id']}/runs", json={})
    assert response.status_code == 503
    assert response.get_json()["error"] == "The lab service is unavailable; try again later."
