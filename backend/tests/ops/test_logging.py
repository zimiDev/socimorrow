import json
import logging

import pytest

from app.utils.logger import JsonFormatter, _StripQuery, redact

SENTINEL = "SENTINEL-do-not-log-5f2c9a"


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.setFormatter(JsonFormatter())
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


@pytest.fixture
def logs(app):
    capture = Capture()
    loggers = [logging.getLogger(n) for n in ("socimorrow", "socimorrow.errors")]
    for logger in loggers:
        logger.addHandler(capture)
    yield capture
    for logger in loggers:
        logger.removeHandler(capture)


def test_request_id_is_propagated_and_logged(app, logs):
    client = app.test_client()
    response = client.get("/api/lab/meta", headers={"X-Request-ID": "trace-123"})
    assert response.headers["X-Request-ID"] == "trace-123"
    entry = next(json.loads(line) for line in logs.lines if "/api/lab/meta" in line)
    assert entry["request_id"] == "trace-123"
    assert entry["method"] == "GET" and entry["path"] == "/api/lab/meta"
    assert entry["status"] == 200 and entry["duration_ms"] >= 0


@pytest.mark.parametrize("bad", ["x" * 65, "has space", 'quote"', ""])
def test_unusable_request_id_is_replaced(app, bad):
    value = app.test_client().get("/health", headers={"X-Request-ID": bad}).headers["X-Request-ID"]
    assert value != bad and len(value) == 32


def test_access_log_has_no_secrets_bodies_or_query(app, logs):
    app.config.update(ACCESS_USERNAME="op", ACCESS_PASSWORD="long-test-password")
    client = app.test_client()
    # rejected login, then an accepted request with a secret in the query and the body
    client.get(f"/api/lab/meta?api_key={SENTINEL}", auth=("op", SENTINEL))
    client.post(f"/api/lab/workspaces?token={SENTINEL}", auth=("op", "long-test-password"),
                json={"name": "w", "description": SENTINEL}, headers={"X-Api-Key": SENTINEL})
    assert any('"status": 401' in line for line in logs.lines)
    assert any('"status": 201' in line for line in logs.lines)
    assert not any(SENTINEL in line or "long-test-password" in line for line in logs.lines)


def test_key_like_values_are_redacted_from_any_message():
    text = redact(f"Authorization: Bearer {SENTINEL} key sk-abcdefghijklmnop ?password={SENTINEL}&a=1")
    assert SENTINEL not in text and "sk-abcdefghijklmnop" not in text
    assert text.endswith("&a=1")


def test_development_server_request_lines_lose_their_query():
    record = logging.LogRecord("werkzeug", logging.INFO, "", 0, '"%s" %s',
                               (f"GET /api/x?token={SENTINEL} HTTP/1.1", 200), None)
    _StripQuery().filter(record)
    assert record.getMessage() == '"GET /api/x?<redacted> HTTP/1.1" 200'


def test_run_lifecycle_is_logged(app, logs):
    client = app.test_client()
    workspace = client.post("/api/lab/workspaces", json={"name": "w"}).get_json()["data"]
    experiment = client.post("/api/lab/experiments", json={
        "workspace_id": workspace["id"], "template": "product_launch",
        "config": {"ticks": 24}, "replicates": 1}).get_json()["data"]
    client.post(f"/api/lab/experiments/{experiment['id']}/populations",
                json={"template": "consumers", "size": 20})
    client.post(f"/api/lab/experiments/{experiment['id']}/runs", json={})
    from .test_shutdown import wait_until

    wait_until(lambda: sum(" completed" in line for line in logs.lines) >= 3)
    messages = [json.loads(line)["message"] for line in logs.lines]
    assert "queued 3 run(s)" in messages
    assert sum(m.endswith(" started") for m in messages) == 3
