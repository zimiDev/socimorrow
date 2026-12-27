#!/usr/bin/env python3
"""Run one example spec against a Decision Lab server (standard library only).

    python docs/examples/run_example.py docs/examples/pricing-decision.json [base_url]

Each section of the spec is the body of one ``/api/lab`` request (see README.md).
The default base URL is http://127.0.0.1:5001. If the server has a login, set
SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD in the environment.
"""

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request


def http_caller(base_url):
    def call(method, path, body=None):
        headers = {"Content-Type": "application/json"}
        user, password = os.environ.get("SOCIMORROW_USERNAME"), os.environ.get("SOCIMORROW_PASSWORD")
        if user and password:
            token = base64.b64encode(f"{user}:{password}".encode()).decode()
            headers["Authorization"] = f"Basic {token}"
        request = urllib.request.Request(
            base_url.rstrip("/") + "/api/lab" + path, method=method, headers=headers,
            data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["data"]
        except urllib.error.HTTPError as error:
            sys.exit(f"{method} {path}: {error.code} {error.read().decode(errors='replace')}")

    return call


def run(spec, call):
    workspace = call("POST", "/workspaces", spec["workspace"])
    experiment = call("POST", "/experiments",
                      {"workspace_id": workspace["id"], **spec["experiment"]})
    base = f"/experiments/{experiment['id']}"
    call("POST", base + "/populations", spec["population"])
    scenarios = {s["name"]: call("POST", base + "/scenarios", s)["id"] for s in spec["scenarios"]}
    for hypothesis in spec["hypotheses"]:
        body = {k: v for k, v in hypothesis.items() if k != "scenario"}
        call("POST", base + "/hypotheses", {**body, "scenario_id": scenarios[hypothesis["scenario"]]})
    call("POST", base + "/runs", {})
    while True:
        runs = call("GET", base + "/runs?limit=200")["items"]
        if all(r["status"] in ("completed", "cancelled", "failed") for r in runs):
            break
        time.sleep(0.5)
    if any(r["status"] != "completed" for r in runs):
        sys.exit("some runs did not complete: " + ", ".join(sorted({r["status"] for r in runs})))
    tournament = call("POST", base + "/tournaments", {})
    report = call("POST", base + "/reports", {"tournament_id": tournament["id"]})
    return {"experiment_id": experiment["id"], "runs": len(runs), "tournament": tournament,
            "report": report}


def summary(result):
    out = [f"experiment {result['experiment_id']}: {result['runs']} runs completed"]
    tournament = result["tournament"]["result"]
    for s in tournament["strategies"]:
        means = "  ".join(f"{m}={v['mean']:.4f}" for m, v in s["means"].items())
        out.append(f"  {s['rank']}. {s['name']:<22} score={s['weighted_sum']:.3f} "
                   f"topsis_rank={s['topsis_rank']} p_first={s['p_first']:.2f}  {means}")
    for hypothesis in result["report"]["content"]["hypotheses"]:
        outcomes = ", ".join(o["outcome"] for o in hypothesis["outcomes"])
        out.append(f"  hypothesis: {hypothesis['statement']} -> {outcomes}")
    for item in tournament["counterarguments"]:
        out.append(f"  caution: {item['text']}")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as handle:
        example = json.load(handle)
    url = sys.argv[2] if len(sys.argv) == 3 else "http://127.0.0.1:5001"
    print(summary(run(example, http_caller(url))))
