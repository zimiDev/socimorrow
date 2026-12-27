"""Shared helpers for the benchmark suites. Every suite uses scratch storage only.

Set ``BENCH_SCRATCH`` to choose the scratch directory (default: a new temp directory).
"""

from __future__ import annotations

import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
REPO = BACKEND.parent
RESULTS = HERE / "results"
sys.path.insert(0, str(BACKEND))


def scratch(name: str) -> Path:
    """An empty scratch directory for one suite; LAB_DB_PATH is pointed into it."""
    root = Path(os.environ.get("BENCH_SCRATCH") or tempfile.mkdtemp(prefix="socimorrow-bench-"))
    path = root / name
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    os.environ["LAB_DB_PATH"] = str(path / "lab.sqlite3")
    return path


def hardware() -> dict:
    cpu = platform.processor()
    with open("/proc/cpuinfo", encoding="utf-8") as handle:
        cpu = next((x.split(":", 1)[1].strip() for x in handle if x.startswith("model name")), cpu)
    try:
        os_name = platform.freedesktop_os_release().get("PRETTY_NAME")
    except OSError:
        os_name = None
    return {"cpu": cpu, "logical_cores": os.cpu_count(),
            "ram_gib": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
            "os": os_name, "kernel": platform.release(), "python": platform.python_version()}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, text=True, capture_output=True, check=True).stdout.strip()


def meta() -> dict:
    return {"date": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_commit": git("rev-parse", "HEAD"),
            "uncommitted_backend_app_files": git("status", "--porcelain", "--", "backend/app").splitlines(),
            "load_average_at_start": [round(x, 2) for x in os.getloadavg()],
            "hardware": hardware()}


def stats(values: list[float], digits: int = 4) -> dict:
    return {"median": round(statistics.median(values), digits), "min": round(min(values), digits),
            "max": round(max(values), digits), "n": len(values)}


def percentiles(seconds: list[float]) -> dict:
    """Nearest-rank percentiles in milliseconds."""
    ordered = sorted(seconds)
    at = lambda q: round(ordered[max(0, math.ceil(q * len(ordered)) - 1)] * 1000, 3)
    return {"n": len(ordered), "p50_ms": at(0.50), "p95_ms": at(0.95), "p99_ms": at(0.99),
            "max_ms": round(ordered[-1] * 1000, 3)}


def timed(call, repeat: int) -> dict:
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        call()
        samples.append(time.perf_counter() - started)
    return percentiles(samples)


def child(script: str, *args, env: dict | None = None) -> dict:
    """Run ``script`` in a fresh interpreter; its last stdout line is a JSON object."""
    out = subprocess.run([sys.executable, str(HERE / script), *map(str, args)], text=True,
                         capture_output=True, env={**os.environ, **(env or {})})
    if out.returncode:
        raise RuntimeError(f"{script} {args} failed:\n{out.stderr[-3000:]}")
    return json.loads(out.stdout.strip().splitlines()[-1])


def write(suite: str, info: dict, data: dict, secrets: tuple = ()) -> Path:
    RESULTS.mkdir(exist_ok=True)
    text = json.dumps({"suite": suite, **info, "load_average_at_end": [round(x, 2) for x in os.getloadavg()],
                       **data}, indent=2) + "\n"
    if any(secret and secret in text for secret in secrets):
        raise SystemExit("refusing to write results: they contain a secret")
    path = RESULTS / f"{suite}.json"
    path.write_text(text, encoding="utf-8")
    print(f"written {path}")
    return path
