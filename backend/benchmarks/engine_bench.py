"""Benchmark rule-based engine runs (no database, no API).

    cd backend && uv run python benchmarks/engine_bench.py

Each repetition runs in a fresh process, so peak RSS and import time are per run.
"""

from __future__ import annotations

import argparse
import json
import resource
import time

from common import child, meta, stats, write

SIZES = (100, 500, 1000, 5000, 10000)


def rss_mib() -> float:
    """Current resident set size (Linux)."""
    with open("/proc/self/statm") as handle:
        return int(handle.read().split()[1]) * resource.getpagesize() / 2**20


def peak_rss_mib() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024  # KiB on Linux


def single(size: int, ticks: int) -> dict:
    rss_start = rss_mib()
    started = time.perf_counter()
    from app.engine import PopulationEngine, SimulationEngine
    imported = time.perf_counter()
    rss_imported = rss_mib()
    population = PopulationEngine().build({"size": size}, seed=1)
    built = time.perf_counter()
    engine = SimulationEngine(population, {"ticks": ticks}, seed=1, keep_events=False)
    ready = time.perf_counter()
    rss_ready = rss_mib()
    result = engine.run_sync()
    done = time.perf_counter()
    if result.status.value != "completed":
        raise SystemExit(f"run ended as {result.status.value}: {result.error}")
    return {"wall_s": done - ready, "import_s": imported - started, "population_build_s": built - imported,
            "engine_init_s": ready - built, "events": result.event_count,
            "agent_steps": result.agent_steps, "log_hash": result.log_hash,
            "rss_interpreter_mib": rss_start, "rss_imported_mib": rss_imported,
            "rss_population_mib": rss_ready, "rss_peak_mib": peak_rss_mib()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticks", type=int, default=48)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--sizes", type=int, nargs="+", default=list(SIZES))
    parser.add_argument("--single", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.single:
        print(json.dumps(single(args.single, args.ticks)))
        return

    info, rows = meta(), []
    for size in args.sizes:
        runs = [child("engine_bench.py", "--single", size, "--ticks", args.ticks)
                for _ in range(args.repeat)]
        first = runs[0]
        row = {
            "agents": size, "ticks": args.ticks,
            "wall_s": stats([r["wall_s"] for r in runs]),
            "events": first["events"], "agent_steps": first["agent_steps"],
            "identical_log_hash": len({r["log_hash"] for r in runs}) == 1,
            "events_per_s": stats([r["events"] / r["wall_s"] for r in runs], 0),
            "agent_steps_per_s": stats([r["agent_steps"] / r["wall_s"] for r in runs], 0),
            "import_s": stats([r["import_s"] for r in runs]),
            "population_build_s": stats([r["population_build_s"] for r in runs]),
            "engine_init_s": stats([r["engine_init_s"] for r in runs]),
            "rss_peak_mib": stats([r["rss_peak_mib"] for r in runs], 1),
            # Resident memory the population and world add, and the peak a whole run adds.
            "kib_per_agent_built": stats(
                [(r["rss_population_mib"] - r["rss_imported_mib"]) * 1024 / size for r in runs], 2),
            "kib_per_agent_peak": stats(
                [(r["rss_peak_mib"] - r["rss_imported_mib"]) * 1024 / size for r in runs], 2),
            "runs": runs,
        }
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "runs"}), flush=True)
    write("engine", info, {"policy": "rule", "keep_events": False, "population": "default spec, seed 1",
                           "repetitions": args.repeat, "results": rows})


if __name__ == "__main__":
    main()
