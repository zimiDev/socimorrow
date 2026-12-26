"""Benchmark rule-based engine runs.

    cd backend && uv run python benchmarks/engine_bench.py

Each size runs in a fresh subprocess so peak RSS is per size.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

SIZES = (100, 500, 1000, 5000)
EXTRA_SIZE = 10000
EXTRA_THRESHOLD_SECONDS = 120.0


def hardware() -> dict:
    cpu = platform.processor()
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as handle:
            cpu = next((line.split(":", 1)[1].strip() for line in handle if line.startswith("model name")), cpu)
    except OSError:
        pass
    try:
        ram = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (ValueError, OSError, AttributeError):
        ram = None
    return {"platform": platform.platform(), "cpu": cpu, "logical_cores": os.cpu_count(),
            "ram_gib": ram, "python": platform.python_version()}


def peak_rss_mib() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def single(size: int, ticks: int, keep_events: bool) -> dict:
    started = time.perf_counter()
    from app.engine import PopulationEngine, SimulationEngine
    imported = time.perf_counter()
    population = PopulationEngine().build({"size": size}, seed=1)
    engine = SimulationEngine(population, {"ticks": ticks}, seed=1, keep_events=keep_events)
    ready = time.perf_counter()
    result = engine.run_sync()
    done = time.perf_counter()
    if result.status.value != "completed":
        raise SystemExit(f"run ended as {result.status.value}: {result.error}")
    wall = done - ready
    return {"agents": size, "ticks": ticks, "keep_events": keep_events,
            "import_seconds": round(imported - started, 3),
            "startup_seconds": round(ready - imported, 3),
            "wall_seconds": round(wall, 3), "events": result.event_count,
            "events_per_second": round(result.event_count / wall),
            "agent_steps": result.agent_steps,
            "agent_steps_per_second": round(result.agent_steps / wall),
            "posts": len(engine.world.posts), "peak_rss_mib": peak_rss_mib(),
            "log_hash": result.log_hash}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticks", type=int, default=48)
    parser.add_argument("--single", type=int)
    parser.add_argument("--keep-events", action="store_true")
    args = parser.parse_args()
    if args.single:
        print(json.dumps(single(args.single, args.ticks, args.keep_events)))
        return

    def run(size: int) -> dict:
        command = [sys.executable, str(Path(__file__).resolve()), "--single", str(size), "--ticks", str(args.ticks)]
        if args.keep_events:
            command.append("--keep-events")
        output = subprocess.run(command, check=True, capture_output=True, text=True).stdout
        row = json.loads(output.strip().splitlines()[-1])
        print(json.dumps(row), flush=True)
        return row

    rows = [run(size) for size in SIZES]
    if rows[-1]["wall_seconds"] < EXTRA_THRESHOLD_SECONDS:
        rows.append(run(EXTRA_SIZE))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = HERE / "results" / f"{stamp}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"timestamp": stamp, "hardware": hardware(), "results": rows}, indent=2) + "\n",
                   encoding="utf-8")
    print(f"written {out}")


if __name__ == "__main__":
    main()
