#!/usr/bin/env python3
"""Smoke test of a running server: probes, UI index and a small offline experiment.

Usage: lab_smoke.py [BASE_URL]   (stdlib only; no external calls)
Reads SOCIMORROW_USERNAME / SOCIMORROW_PASSWORD when the server needs a login.
"""

import base64
import json
import os
import sys
import time
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3000").rstrip("/")
HEADERS = {}
if os.environ.get("SOCIMORROW_USERNAME"):
    pair = f"{os.environ['SOCIMORROW_USERNAME']}:{os.environ.get('SOCIMORROW_PASSWORD', '')}"
    HEADERS["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()


def fetch(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {**HEADERS, **({"Content-Type": "application/json"} if data else {})}
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data, headers), timeout=30) as r:
        return r.read().decode()


def api(path, body=None):
    return json.loads(fetch("/api/lab" + path, body))["data"]


def wait(what, check, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if value := check():
                return value
        except OSError:
            pass
        time.sleep(0.5)
    raise SystemExit(f"smoke test: timed out waiting for {what}")


wait("/ready", lambda: json.loads(fetch("/ready"))["status"] == "ready")
assert json.loads(fetch("/health"))["status"] == "ok"
print("health and ready: ok")
print("meta: engine", api("/meta")["engine_version"])
if "--no-ui" not in sys.argv:
    assert "<div id=\"app\"" in fetch("/"), "UI index is missing"
    print("ui index: ok")

workspace = api("/workspaces", {"name": "smoke"})
experiment = api("/experiments", {"workspace_id": workspace["id"], "template": "product_launch",
                                  "config": {"ticks": 24}, "replicates": 1})["id"]
api(f"/experiments/{experiment}/populations", {"template": "consumers", "size": 60})
api(f"/experiments/{experiment}/runs", {})


def finished():
    runs = api(f"/experiments/{experiment}/runs")["items"]
    return runs if all(r["status"] in ("completed", "failed", "cancelled") for r in runs) else None


runs = wait("the runs", finished)
assert {r["status"] for r in runs} == {"completed"}, runs
scenarios = api(f"/experiments/{experiment}/compare")["scenarios"]
print(f"offline experiment: {len(runs)} runs completed, {len(scenarios)} scenarios compared")
