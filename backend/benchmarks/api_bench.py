"""API latency: the real core app (create_app) served by waitress on a scratch port.

    cd backend && uv run python benchmarks/api_bench.py [--port 4180]

One sequential client on loopback over a keep-alive connection; rate limits off.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import time

import lab_fixture
from common import HERE, meta, percentiles, scratch, write


def serve(port: int) -> None:
    from waitress import serve as waitress_serve

    from app import create_app

    waitress_serve(create_app(), host="127.0.0.1", port=port, threads=8)


class Client:
    def __init__(self, port: int) -> None:
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=300)

    def request(self, method: str, path: str, body: dict | None = None) -> tuple[float, int, bytes]:
        started = time.perf_counter()
        self.connection.request(method, path, None if body is None else json.dumps(body),
                                {"Content-Type": "application/json"} if body is not None else {})
        response = self.connection.getresponse()
        content = response.read()
        elapsed = time.perf_counter() - started
        if response.status >= 300:
            raise RuntimeError(f"{method} {path}: {response.status} {content[:300]!r}")
        return elapsed, response.status, content

    def data(self, method: str, path: str, body: dict | None = None):
        return json.loads(self.request(method, path, body)[2])["data"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4180)
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.serve:
        serve(args.port)
        return

    info = meta()
    path = scratch("api")
    log = open(path / "server.log", "w")
    server = subprocess.Popen([sys.executable, str(HERE / "api_bench.py"), "--serve", "--port", str(args.port)],
                              stdout=log, stderr=log, env={**os.environ, "RATE_LIMIT_EXPENSIVE": "off"})
    try:
        for _ in range(200):
            if server.poll() is not None:
                raise RuntimeError("server exited; is the port in use? see server.log")
            try:
                Client(args.port).request("GET", "/health")
                break
            except OSError:
                time.sleep(0.05)
        rows = measure(Client(args.port))
    finally:
        server.terminate()
        server.wait(10)
    write("api", info, {"server": "create_app() served by waitress (8 threads) on loopback",
                        "client": "one sequential http.client, keep-alive", "results": rows})


def measure(client: Client) -> list[dict]:
    rows: list[dict] = []

    def bench(name: str, method: str, path: str, count: int, body=None, note: str = "") -> None:
        samples, size = [], 0
        for i in range(count):
            elapsed, _, content = client.request(method, path, body(i) if callable(body) else body)
            samples.append(elapsed)
            size = len(content)
        rows.append({"endpoint": name, "method": method, "response_bytes": size, "note": note,
                     **percentiles(samples)})
        print(json.dumps(rows[-1]), flush=True)

    lab = "/api/lab"
    workspace = client.data("POST", f"{lab}/workspaces", {"name": "bench"})["id"]

    def experiment(i) -> dict:
        return {"workspace_id": workspace, "title": f"Experiment {i}", "research_question": "Synthetic",
                "decision_objective": "Synthetic", "config": {"ticks": 48}, "objectives": lab_fixture.OBJECTIVES}

    main_id = client.data("POST", f"{lab}/experiments", experiment("main"))["id"]
    for i in range(49):
        client.data("POST", f"{lab}/experiments", experiment(f"seed-{i}"))
    client.data("POST", f"{lab}/experiments/{main_id}/populations",
                {"template": "general_public", "size": 500, "seed": 1})
    for name, baseline, steps in lab_fixture.SCENARIOS:
        client.data("POST", f"{lab}/experiments/{main_id}/scenarios",
                    {"name": name, "baseline": baseline, "interventions": steps})
    client.data("POST", f"{lab}/experiments/{main_id}/runs", {"replicates": 5})
    deadline = time.monotonic() + 600
    while True:
        runs = client.data("GET", f"{lab}/experiments/{main_id}/runs?limit=200")["items"]
        if all(r["status"] == "completed" for r in runs):
            break
        if any(r["status"] in ("failed", "cancelled") for r in runs) or time.monotonic() > deadline:
            raise RuntimeError("seed runs did not complete")
        time.sleep(0.2)

    data_note = "3 scenarios x 5 replicates, 500 agents, 48 ticks"
    bench("/health", "GET", "/health", 200)
    bench("/api/lab/meta", "GET", f"{lab}/meta", 200)
    bench("list experiments", "GET", f"{lab}/experiments?limit=50", 200, note="50 experiments")
    bench("population preview", "POST", f"{lab}/populations/preview", 100,
          {"template": "general_public", "size": 1000, "seed": 1}, "1000 agents")
    bench("compare", "GET", f"{lab}/experiments/{main_id}/compare", 50, note=data_note)
    bench("export zip", "GET", f"{lab}/experiments/{main_id}/export?format=zip", 20,
          note=data_note + "; no tournaments or reports stored yet")
    client.data("POST", f"{lab}/experiments/{main_id}/tournaments", {})
    bench("report generation", "POST", f"{lab}/experiments/{main_id}/reports", 30, {},
          data_note + "; 1 stored tournament; no LLM narrative")
    bench("tournament", "POST", f"{lab}/experiments/{main_id}/tournaments", 30, {},
          data_note + "; 3 strategies, 1000 bootstrap iterations")
    bench("create experiment", "POST", f"{lab}/experiments", 200, experiment,
          "no template; database grows from 50 to 250 experiments")
    return rows


if __name__ == "__main__":
    main()
