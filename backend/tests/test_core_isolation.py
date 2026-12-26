"""The core runtime starts and serves without the optional legacy pipeline.

Runtime checks use a subprocess (fresh ``sys.modules``); the import audit is
static, so it also holds in an environment with the legacy extra installed.
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import create_app, lab
from app.config import Config

BACKEND = Path(__file__).resolve().parents[1]
APP = BACKEND / "app"

LEGACY_DEPENDENCIES = {
    "camel", "oasis", "zep_cloud", "torch", "transformers", "sentence_transformers",
    "unstructured", "fitz", "pymupdf", "charset_normalizer", "chardet", "mcp",
}
CORE_THIRD_PARTY = {"flask", "flask_cors", "werkzeug", "waitress", "openai", "httpx",
                    "numpy", "dotenv"}
CORE_FILES = sorted(
    [*(APP / "engine").rglob("*.py"), *(APP / "lab").rglob("*.py"),
     *(APP / "providers").rglob("*.py"), APP / "api" / "__init__.py", APP / "api" / "lab.py",
     APP / "__init__.py", APP / "config.py", APP / "runtime.py", APP / "security.py",
     APP / "legacy.py", BACKEND / "serve.py"])


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(BACKEND).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _module_file(name: str) -> Path | None:
    base = BACKEND.joinpath(*name.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


# Their function bodies are the gate into the legacy pipeline; they run only when
# it is enabled, so only their module-level imports belong to the core graph.
LEGACY_GATES = {APP / "legacy.py", APP / "api" / "__init__.py"}


def _imports(path: Path):
    """Imported module names, including imports inside functions (except in the gates)."""

    package = _module_name(path).split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body if path in LEGACY_GATES else ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = package[:len(package) - node.level + 1] if node.level else []
            base = ".".join(prefix + (node.module.split(".") if node.module else []))
            yield base
            # "from package import submodule"
            yield from (f"{base}.{a.name}" for a in node.names if _module_file(f"{base}.{a.name}"))


def test_core_import_graph_never_reaches_legacy_code_or_dependencies():
    pending, seen, third_party = list(CORE_FILES), set(), set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        for name in _imports(path):
            top = name.split(".")[0]
            if top == "app":
                # Importing a.b.c also runs a and a.b.
                parts = name.split(".")
                for end in range(1, len(parts) + 1):
                    if found := _module_file(".".join(parts[:end])):
                        pending.append(found)
            elif top not in sys.stdlib_module_names:
                third_party.add(top)
    reached = {p.relative_to(BACKEND).as_posix() for p in seen}
    assert not {p for p in reached if p.startswith(("app/services/", "app/models/"))}
    assert not reached & {"app/api/graph.py", "app/api/simulation.py", "app/api/report.py",
                          "app/api/analytics.py", "app/api/guards.py", "app/utils/llm_client.py",
                          "app/utils/file_parser.py", "app/utils/zep.py"}
    assert third_party <= CORE_THIRD_PARTY, third_party - CORE_THIRD_PARTY


def test_core_app_serves_without_loading_legacy(tmp_path):
    code = f"""
import json, sys
from app.config import Config
Config.LAB_DB_PATH = {str(tmp_path / 'lab.sqlite3')!r}
Config.UPLOAD_FOLDER = {str(tmp_path / 'uploads')!r}
from app import create_app
client = create_app().test_client()
codes = [client.get(p).status_code for p in ('/health', '/api/lab/meta', '/api/graph/project/list')]
print(json.dumps([codes, sorted(
    m for m in sys.modules
    if m.split('.')[0] in {LEGACY_DEPENDENCIES!r} or m.startswith(('app.services', 'app.models')))]))
"""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("SOCIMORROW_", "LAB_", "FLASK_"))}
    env["SOCIMORROW_ENABLE_LEGACY"] = "false"
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    codes, loaded = json.loads(out.stdout.strip().splitlines()[-1])
    assert codes == [200, 200, 503]
    assert loaded == []


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(Config, "ACCESS_USERNAME", "")
    monkeypatch.setattr(Config, "ACCESS_PASSWORD", "")
    yield create_app().test_client()
    lab.close_service(Config.LAB_DB_PATH)


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/graph/project/list"),
    ("POST", "/api/graph/ontology/generate"),
    ("GET", "/api/simulation"),
    ("POST", "/api/simulation/start"),
    ("GET", "/api/report/report_0123456789ab"),
    ("DELETE", "/api/report/report_0123456789ab"),
])
def test_legacy_routes_answer_503_when_disabled(client, method, path):
    response = client.open(path, method=method)
    assert response.status_code == 503
    assert response.get_json() == {"success": False, "error": "legacy pipeline disabled"}


def test_enabled_but_not_installed_still_starts(monkeypatch, client):
    monkeypatch.setattr(Config, "ENABLE_LEGACY", True)
    monkeypatch.setattr("app.legacy.missing_dependencies", lambda: ["camel"])
    other = create_app().test_client()
    assert other.get("/health").status_code == 200
    assert other.get("/api/graph/project/list").status_code == 503
