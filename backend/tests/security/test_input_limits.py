"""Malformed and oversized input must be refused with a 4xx, and limits must hold."""

import threading
import time

import pytest

from app.lab import services
from lab.conftest import small_experiment


def _post(api, path, raw: str):
    return api.raw.post("/api/lab" + path, data=raw, content_type="application/json")


def test_deeply_nested_json_is_a_client_error(api):
    response = _post(api, "/workspaces", '{"name":' + "[" * 100_000 + "}")
    assert response.status_code == 400 and "nested" in response.get_json()["error"]


@pytest.mark.parametrize("raw", ['{"name":"\\ud800"}', '{"name":"a","\\udfff":1}',
                                 '{"name":"a","description":"x\\udc00"}'])
def test_lone_surrogates_are_refused(api, raw):
    response = _post(api, "/workspaces", raw)
    assert response.status_code == 400 and "Unicode" in response.get_json()["error"]


def test_denormal_edge_probability_does_not_crash(api):
    stats = api.post("/populations/preview", {
        "spec": {"size": 100, "network": {"type": "random", "p": 5e-324}}})["stats"]
    assert stats["network"]["edges"] == 0


def test_oversized_body_is_refused(api):
    assert _post(api, "/workspaces", '{"name":"' + "a" * 300_000 + '"}').status_code == 413


@pytest.mark.parametrize("path", [
    "/runs/run_000000000000/events?limit=2001", "/experiments?limit=201",
    "/experiments?offset=-1", "/runs/run_000000000000/metrics?limit=100000"])
def test_page_sizes_are_bounded(api, path):
    assert api.raw.get("/api/lab" + path).status_code == 400


@pytest.mark.parametrize("body", [
    {"spec": {"size": 10**6}}, {"spec": {"size": 10, "network": {"type": "small_world", "k": 10**6}}}])
def test_population_size_is_bounded(api, body):
    api.post("/populations/preview", body, expect=400)


def test_concurrent_requests_cannot_exceed_the_run_queue(app, api, service, monkeypatch):
    experiment_id, _ = small_experiment(api, size=20, ticks=3)
    object.__setattr__(service.runs.settings, "max_queued_runs", 6)  # shared frozen settings
    service.runs.submit = lambda run_id: None  # keep every run queued
    real = services.load_population
    monkeypatch.setattr(services, "load_population", lambda row: (time.sleep(0.2), real(row))[1])
    codes = []

    def create():
        response = app.test_client().post(f"/api/lab/experiments/{experiment_id}/runs",
                                          json={"replicates": 5})
        codes.append(response.status_code)

    threads = [threading.Thread(target=create) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [202, 429, 429, 429]
    assert service.store.count("runs", {"status": "queued"}) == 5


def test_request_threads_do_not_accumulate_database_connections(app, service):
    for _ in range(30):
        thread = threading.Thread(target=lambda: app.test_client().get("/api/lab/workspaces"))
        thread.start()
        thread.join()
    assert len(service.store._connections) <= 3  # this thread and the last request
