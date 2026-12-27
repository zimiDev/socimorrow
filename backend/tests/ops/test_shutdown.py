"""SIGTERM against the real production server, then a restart on the same data."""

import base64
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "SENTINEL-shutdown-password-77aa"
AUTH = "Basic " + base64.b64encode(f"op:{PASSWORD}".encode()).decode()


def wait_until(predicate, timeout=60.0):
    deadline = time.monotonic() + timeout
    while not (value := predicate()):
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)
    return value


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    def __init__(self, root: Path):
        self.port = free_port()
        self.output = root / "server.log"
        (root / "dist").mkdir(exist_ok=True)
        (root / "dist" / "index.html").write_text("<!doctype html>")
        self.env = {
            **os.environ, "LAB_DB_PATH": str(root / "data" / "lab.sqlite3"),
            "LOG_DIR": str(root / "logs"), "LOG_FORMAT": "json", "FRONTEND_DIST": str(root / "dist"),
            "FLASK_HOST": "127.0.0.1", "FLASK_PORT": str(self.port), "FLASK_DEBUG": "false",
            "SOCIMORROW_USERNAME": "op", "SOCIMORROW_PASSWORD": PASSWORD,
            "SOCIMORROW_PROVIDER": "offline", "SOCIMORROW_ENABLE_LEGACY": "false",
            "LAB_MAX_CONCURRENT_RUNS": "1", "LAB_CHECKPOINT_EVERY": "1000",
            "RATE_LIMIT_EXPENSIVE": "off", "SHUTDOWN_TIMEOUT_SECONDS": "20",
        }
        self.process = None

    def start(self):
        with open(self.output, "ab") as out:
            self.process = subprocess.Popen([sys.executable, "serve.py"], cwd=BACKEND, env=self.env,
                                            stdout=out, stderr=subprocess.STDOUT)

        def ready():
            assert self.process.poll() is None, self.output.read_text()[-3000:]
            try:
                return self.call("/ready")["status"] == "ready"
            except OSError:
                return False

        wait_until(ready)

    def call(self, path, body=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", headers={"Authorization": AUTH},
            data=None if body is None else json.dumps(body).encode())
        if body is not None:
            request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
        return payload.get("data", payload)

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(10)


@pytest.fixture
def server(tmp_path):
    instance = Server(tmp_path)
    yield instance
    instance.stop()


def start_run(server, ticks, size):
    workspace = server.call("/api/lab/workspaces", {"name": "w"})
    experiment = server.call("/api/lab/experiments", {
        "workspace_id": workspace["id"], "template": "product_launch",
        "config": {"ticks": ticks}, "replicates": 1})
    server.call(f"/api/lab/experiments/{experiment['id']}/populations",
                {"template": "consumers", "size": size})
    baseline = server.call(f"/api/lab/experiments/{experiment['id']}/scenarios")["items"][0]
    runs = f"/api/lab/experiments/{experiment['id']}/runs"
    return lambda: server.call(runs, {"scenario_ids": [baseline["id"]]})["runs"][0]["id"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_sigterm_checkpoints_the_run_and_a_restart_finishes_it(server, tmp_path):
    server.start()
    create = start_run(server, ticks=200, size=600)
    first = create()
    queued = create()  # waits behind the first (one worker)
    wait_until(lambda: server.call(f"/api/lab/runs/{first}")["progress"]["tick"] >= 3)

    server.process.send_signal(signal.SIGTERM)
    assert server.process.wait(30) == 0
    checkpoint = tmp_path / "data" / "checkpoints" / f"{first}.json"
    assert checkpoint.is_file(), "no checkpoint; did the run finish before the signal?"
    stopped_at = json.loads(checkpoint.read_text())["tick"]
    assert 3 <= stopped_at < 200

    server.start()
    done = wait_until(lambda: (run := server.call(f"/api/lab/runs/{first}"))["status"] == "completed"
                      and run, timeout=120)
    wait_until(lambda: server.call(f"/api/lab/runs/{queued}")["status"] == "completed", timeout=120)
    # Resumed from the checkpoint, and identical to a run that was never interrupted.
    second = create()
    other = wait_until(lambda: (run := server.call(f"/api/lab/runs/{second}"))["status"] == "completed"
                       and run, timeout=120)
    assert done["log_hash"] == other["log_hash"]

    text = server.output.read_text()
    assert f"run {first} resumed from checkpoint" in text
    assert "shutdown complete" in text
    assert PASSWORD not in text and AUTH.split()[1] not in text
