"""Replicated experiment throughput: ExperimentRunner (in memory) and the lab RunManager (persisted).

    cd backend && uv run python benchmarks/experiment_bench.py
"""

from __future__ import annotations

import argparse
import json
import time

import lab_fixture
from common import child, meta, scratch, stats, write

CONCURRENCY = (1, 2, 4)


def runner(workers: int, size: int, replicates: int, ticks: int) -> dict:
    from app.engine import ExperimentRunner, Scenario

    scenarios = [Scenario(name, interventions=steps, baseline=base) for name, base, steps in lab_fixture.SCENARIOS]
    experiment = ExperimentRunner({"size": size}, scenarios, replications=replicates, base_seed=1,
                                  config={"ticks": ticks}, max_workers=workers)
    started = time.perf_counter()
    result = experiment.run()
    wall = time.perf_counter() - started
    if any(r.status != "completed" for r in result.runs):
        raise SystemExit("a run did not complete")
    return {"wall_s": wall, "runs": len(result.runs),
            "log_hashes": [r.log_hash for r in result.runs]}


def manager(workers: int, size: int, replicates: int, ticks: int) -> dict:
    path = scratch(f"experiment-{workers}")
    service = lab_fixture.lab_service(path / "lab.sqlite3", max_concurrent_runs=workers)
    experiment_id = lab_fixture.design(service, size, ticks)
    started = time.perf_counter()
    service.create_runs(experiment_id, {"replicates": replicates})
    submitted = time.perf_counter()
    rows = lab_fixture.wait(service, experiment_id)
    wall = time.perf_counter() - started
    failed = [r for r in rows if r["status"] != "completed"]
    service.close()
    if failed:
        raise SystemExit(f"runs failed: {failed}")
    return {"wall_s": wall, "submit_s": submitted - started, "runs": len(rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", type=int, default=500)
    parser.add_argument("--replicates", type=int, default=5)
    parser.add_argument("--ticks", type=int, default=48)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--child", nargs=2, metavar=("MODE", "WORKERS"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    shape = (args.agents, args.replicates, args.ticks)
    if args.child:
        mode, workers = args.child
        print(json.dumps({"runner": runner, "manager": manager}[mode](int(workers), *shape)))
        return

    info, rows, hashes = meta(), [], set()
    for mode, label in (("runner", "ExperimentRunner"), ("manager", "lab RunManager")):
        base = None
        for workers in CONCURRENCY:
            runs = [child("experiment_bench.py", "--child", mode, workers, "--agents", args.agents,
                          "--replicates", args.replicates, "--ticks", args.ticks)
                    for _ in range(args.repeat)]
            for run in runs:
                if digest := run.pop("log_hashes", None):
                    hashes.add(tuple(digest))
            wall = stats([r["wall_s"] for r in runs])
            base = base or wall["median"]
            rows.append({"executor": label, "concurrency": workers, "wall_s": wall,
                         "speedup_vs_1": round(base / wall["median"], 3),
                         "runs_per_s": round(runs[0]["runs"] / wall["median"], 3), "samples": runs})
            print(label, workers, wall, rows[-1]["speedup_vs_1"], flush=True)
    write("experiment", info, {
        "policy": "rule", "agents": args.agents, "ticks": args.ticks, "replicates": args.replicates,
        "scenarios": len(lab_fixture.SCENARIOS), "repetitions": args.repeat,
        "runner_identical_log_hashes_across_concurrency": len(hashes) == 1, "results": rows})


if __name__ == "__main__":
    main()
