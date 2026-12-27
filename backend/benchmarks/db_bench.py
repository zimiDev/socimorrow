"""SQLite query timings and storage per run.

    cd backend && uv run python benchmarks/db_bench.py
"""

from __future__ import annotations

import json
import sqlite3

import lab_fixture
from common import meta, scratch, timed, write

SIZES = (100, 500, 1000)
REPLICATES = 5


def database_bytes(service) -> int:
    connection = service.store.connection()
    connection.execute("VACUUM")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return (service.runs.data_dir / "lab.sqlite3").stat().st_size


def one(size: int) -> dict:
    path = scratch(f"db-{size}")
    service = lab_fixture.lab_service(path / "lab.sqlite3")
    experiment_id = lab_fixture.design(service, size, 48)
    before = database_bytes(service)
    service.create_runs(experiment_id, {"replicates": REPLICATES})
    rows = lab_fixture.wait(service, experiment_id)
    if any(r["status"] != "completed" for r in rows):
        raise SystemExit("runs failed")
    after = database_bytes(service)
    run_id = rows[0]["id"]
    events_file = service.runs.events_path(run_id)
    ticks = service.run_metrics(run_id, 0, 500)["ticks"]
    middle = service.events(run_id, 0, 1000)["next_cursor"]
    row = {
        "agents": size, "ticks": 48, "runs": len(rows),
        "metrics_per_tick": len(ticks[0]) - 1,
        "database_bytes_before_runs": before, "database_bytes_after_runs": after,
        "database_bytes_per_run": round((after - before) / len(rows)),
        "events_jsonl_bytes_per_run": round(sum(service.runs.events_path(r["id"]).stat().st_size
                                                for r in rows) / len(rows)),
        "events_in_first_run": sum(1 for _ in open(events_file, "rb")),
        "queries": {
            "run_metrics service call (48 tick rows, final metrics, summary)":
                timed(lambda: service.run_metrics(run_id, 0, 500), 200),
            "run_ticks SELECT with JSON decoding (48 rows)":
                timed(lambda: service.store.find("run_ticks", {"run_id": run_id}, order="tick"), 200),
            "events page, 500 events from the start (JSONL file, not SQLite)":
                timed(lambda: service.events(run_id, 0, 500), 200),
            "events page, 500 events from the middle (JSONL file)":
                timed(lambda: service.events(run_id, middle, 500), 200),
            "list runs page (15 runs)":
                timed(lambda: service.list_runs(experiment_id, 0, 50), 100),
        },
    }
    service.close()
    return row


def fifty_metrics() -> dict:
    """The engine records fewer than 50 metrics per tick; time the same table shape with 50."""
    path = scratch("db-50") / "synthetic.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE run_ticks (run_id TEXT, tick INTEGER, data TEXT, "
                       "PRIMARY KEY (run_id, tick)) WITHOUT ROWID")
    data = json.dumps({f"metric_{i}": i / 7 for i in range(50)})
    connection.executemany("INSERT INTO run_ticks VALUES (?, ?, ?)",
                           [(f"run_{r}", t, data) for r in range(100) for t in range(48)])
    connection.commit()
    query = "SELECT data FROM run_ticks WHERE run_id = ? ORDER BY tick"
    result = timed(lambda: [json.loads(r[0]) for r in connection.execute(query, ("run_50",))], 500)
    connection.close()
    return {"rows": "48 ticks x 50 metrics, table holding 100 runs", "query_with_json_decoding": result}


def main() -> None:
    info = meta()
    rows = []
    for size in SIZES:
        rows.append(one(size))
        print(json.dumps(rows[-1]), flush=True)
    write("database", info, {"sqlite_version": sqlite3.sqlite_version, "journal_mode": "WAL",
                             "results": rows, "synthetic_50_metrics": fifty_metrics()})


if __name__ == "__main__":
    main()
