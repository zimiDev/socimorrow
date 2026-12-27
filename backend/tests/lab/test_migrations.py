import shutil
import sqlite3

import pytest

from app.lab import migrations
from app.lab.store import SQLiteStore


def connect(path):
    return sqlite3.connect(path, isolation_level=None)


def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


ALL = [v for v, _, _ in migrations.available()]


def test_fresh_database(tmp_path):
    conn = connect(tmp_path / "a.db")
    assert migrations.migrate(conn) == ALL
    assert migrations.current_version(conn) == ALL[-1]
    assert {"schema_version", "experiments", "runs", "reports"} <= tables(conn)


def test_upgrade_from_0001_keeps_data(tmp_path):
    conn = connect(tmp_path / "a.db")
    assert migrations.migrate(conn, target=1) == [1]
    conn.execute("INSERT INTO workspaces VALUES ('ws_000000000000','w','','t','t',1)")
    assert migrations.migrate(conn) == ALL[1:]
    assert conn.execute("SELECT name FROM workspaces").fetchone()[0] == "w"
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='runs_status'").fetchone()


def test_rerun_is_idempotent(tmp_path):
    conn = connect(tmp_path / "a.db")
    migrations.migrate(conn)
    assert migrations.migrate(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(ALL)


def test_failed_migration_rolls_back(tmp_path):
    directory = tmp_path / "migrations"
    shutil.copytree(migrations.DIRECTORY, directory)
    bad = directory / f"{ALL[-1] + 1:04d}_bad.sql"
    bad.write_text("CREATE TABLE extra (x);\nINSERT INTO missing VALUES (1);\n")
    conn = connect(tmp_path / "a.db")
    with pytest.raises(sqlite3.OperationalError):
        migrations.migrate(conn, directory)
    assert migrations.current_version(conn) == ALL[-1]
    assert "extra" not in tables(conn)


def test_newer_database_is_refused(tmp_path):
    conn = connect(tmp_path / "a.db")
    migrations.migrate(conn)
    conn.execute("INSERT INTO schema_version VALUES (99, 'future', 't')")
    with pytest.raises(migrations.MigrationError):
        migrations.migrate(conn)


def test_store_uses_wal_and_foreign_keys(tmp_path):
    store = SQLiteStore(str(tmp_path / "s.db"))
    conn = store.connection()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with pytest.raises(sqlite3.IntegrityError):
        store.insert("experiments", {
            "id": "exp_000000000000", "workspace_id": "ws_000000000000", "title": "t",
            "research_question": "q", "decision_objective": "o", "status": "draft",
            "base_seed": 0, "replicates": 1, "config": {}, "budget": {}, "objectives": [],
            "created_at": "t", "updated_at": "t", "schema_version": 1})
    with pytest.raises(ValueError):
        store.find("workspaces", {"name; DROP TABLE runs": 1})
    store.close()


@pytest.mark.parametrize("call", [
    lambda s: s.update("workspaces", {"id": "x"}, {"name = 'x', id": "y"}),
    lambda s: s.update("nope", {"id": "x"}, {"name": "y"}),
    lambda s: s.find("workspaces", columns=("id, sql",)),
    lambda s: s.find("workspaces", {"1=1 OR id": "x"}),
    lambda s: s.find("workspaces", order="name; DROP TABLE runs"),
    lambda s: s.count("sqlite_master; --"),
    lambda s: s.delete("workspaces", {"nope": "x"}),
    lambda s: s.insert("workspaces", {"nope": "x"}),
    lambda s: s.child_counts("nope", ["x"], ("runs",)),
])
def test_identifiers_outside_the_schema_are_refused(tmp_path, call):
    store = SQLiteStore(str(tmp_path / "lab.sqlite3"))
    with pytest.raises(ValueError):
        call(store)
    store.close()
