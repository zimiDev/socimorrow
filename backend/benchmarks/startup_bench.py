"""Cold start of the core app and serve.py time to the first /health answer.

    cd backend && uv run python benchmarks/startup_bench.py [--port 4181]

"Cold" means a new interpreter; the OS file cache and .pyc files are warm.
serve.py needs a built frontend (npm run build).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

from common import BACKEND, child, meta, scratch, stats, write

REPEAT = 10


def create() -> dict:
    started = time.perf_counter()
    from app import create_app
    create_app()
    return {"create_app_s": time.perf_counter() - started}


def serve_once(port: int, env: dict) -> float:
    started = time.perf_counter()
    process = subprocess.Popen([sys.executable, str(BACKEND / "serve.py")], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while time.perf_counter() - started < 60:
            if process.poll() is not None:
                raise RuntimeError("serve.py exited (port in use, or frontend not built?)")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1):
                    return time.perf_counter() - started
            except OSError:
                time.sleep(0.005)
        raise RuntimeError("no answer from /health")
    finally:
        process.terminate()
        process.wait(10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4181)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(create()))
        return

    info = meta()
    path = scratch("startup")
    samples, process_walls = [], []
    for _ in range(REPEAT):
        started = time.perf_counter()
        samples.append(child("startup_bench.py", "--child")["create_app_s"])
        process_walls.append(time.perf_counter() - started)
    env = {**os.environ, "SOCIMORROW_USERNAME": "bench", "SOCIMORROW_PASSWORD": "bench-only",
           "FLASK_HOST": "127.0.0.1", "FLASK_PORT": str(args.port), "LAB_DB_PATH": str(path / "serve.sqlite3")}
    health = [serve_once(args.port, env) for _ in range(REPEAT)]
    write("startup", info, {"repetitions": REPEAT,
                            "create_app_s": stats(samples),
                            "create_app_process_s": stats(process_walls),
                            "serve_py_first_health_s": stats(health)})
    print(stats(samples), stats(process_walls), stats(health))


if __name__ == "__main__":
    main()
