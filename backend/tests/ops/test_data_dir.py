"""SOCIMORROW_DATA_DIR moves every storage path; the specific variables still win."""

import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
PROBE = """
import json
from app.config import Config
from app.utils.logger import LOG_DIR
print(json.dumps([Config.LAB_DB_PATH, Config.UPLOAD_FOLDER,
                  Config.OASIS_SIMULATION_DATA_DIR, LOG_DIR]))
"""


def paths(**variables) -> list[str]:
    # Set to empty rather than removed, so a developer's .env cannot fill them in
    env = {**os.environ, "SOCIMORROW_DATA_DIR": "", "LAB_DB_PATH": "", "LOG_DIR": "", **variables}
    out = subprocess.run([sys.executable, "-B", "-c", PROBE], cwd=BACKEND, env=env,
                         capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout.splitlines()[-1])


def test_default_paths_are_in_the_backend_directory():
    assert paths() == [str(BACKEND / p) for p in
                       ("data/lab.sqlite3", "uploads", "uploads/simulations", "logs")]


def test_data_dir_moves_everything(tmp_path):
    assert paths(SOCIMORROW_DATA_DIR=str(tmp_path)) == [str(tmp_path / p) for p in
        ("data/lab.sqlite3", "uploads", "uploads/simulations", "logs")]


def test_specific_variables_win(tmp_path):
    found = paths(SOCIMORROW_DATA_DIR=str(tmp_path), LAB_DB_PATH=str(tmp_path / "x.db"),
                  LOG_DIR=str(tmp_path / "l"))
    assert found[0] == str(tmp_path / "x.db") and found[3] == str(tmp_path / "l")
