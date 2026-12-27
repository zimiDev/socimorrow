"""Lab tests use a database in the per-test temporary directory (see tests/conftest.py)."""

import threading
import time

import pytest

from app import create_app, lab
from app.config import Config


class Client:
    """The Flask test client, unwrapping the JSON envelope."""

    def __init__(self, flask_client):
        self.raw = flask_client

    def call(self, method, path, expect=None, **kwargs):
        response = self.raw.open("/api/lab" + path, method=method, **kwargs)
        payload = response.get_json()
        if expect is None:
            assert response.status_code < 300 and payload["success"], (response.status_code, payload)
            return payload["data"]
        assert response.status_code == expect, (response.status_code, payload)
        assert payload["success"] is False
        return payload["error"]

    def get(self, path, **kwargs):
        return self.call("GET", path, **kwargs)

    def post(self, path, body=None, **kwargs):
        return self.call("POST", path, json=body or {}, **kwargs)

    def patch(self, path, body, **kwargs):
        return self.call("PATCH", path, json=body, **kwargs)

    def delete(self, path, **kwargs):
        return self.call("DELETE", path, **kwargs)


@pytest.fixture
def app(monkeypatch):
    for name in ("RATE_LIMIT_EXPENSIVE", "RATE_LIMIT_AUTH"):
        monkeypatch.setenv(name, "off")
    monkeypatch.delenv("SOCIMORROW_PROVIDER", raising=False)
    monkeypatch.setattr(Config, "ZEP_API_KEY", None)
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    yield create_app()
    lab.close_service(Config.LAB_DB_PATH)


@pytest.fixture
def api(app):
    return Client(app.test_client())


@pytest.fixture
def service(app):
    from app.api.lab import settings_from

    return lab.get_service(settings_from(app.config))


def wait_for(predicate, timeout=60.0):
    deadline = time.monotonic() + timeout
    while not (value := predicate()):
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)
    return value


def wait_runs(api, experiment_id, statuses=("completed", "failed", "cancelled"), timeout=120.0):
    def done():
        runs = api.get(f"/experiments/{experiment_id}/runs?limit=200")["items"]
        return runs if all(r["status"] in statuses for r in runs) else None

    return wait_for(done, timeout)


class Gate:
    """Holds a run inside one tick until released."""

    def __init__(self, tick):
        self.tick = tick
        self.reached = threading.Event()
        self.release = threading.Event()

    def __call__(self, run_id, tick):
        if tick == self.tick and not self.release.is_set():
            self.reached.set()
            assert self.release.wait(30)


def small_experiment(api, size=40, ticks=20, **extra):
    """A workspace, an experiment with a population and a lone baseline."""
    workspace = api.post("/workspaces", {"name": "ws"})
    experiment = api.post("/experiments", {
        "workspace_id": workspace["id"], "title": "t", "research_question": "q?",
        "decision_objective": "o", "config": {"ticks": ticks}, "replicates": 1, **extra})
    api.post(f"/experiments/{experiment['id']}/populations", {"template": "consumers", "size": size})
    baseline = api.post(f"/experiments/{experiment['id']}/scenarios",
                        {"name": "Baseline", "baseline": True})
    return experiment["id"], baseline["id"]
