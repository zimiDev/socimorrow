"""Keep every test away from the real uploads directory.

``create_app`` reconciles persisted run, task and report state at startup (legacy
pipeline), so the storage roots must point at a temporary directory before any
test builds an app.

Tests of the optional legacy pipeline are marked ``legacy``. They are skipped
when the ``legacy`` extra is not installed, so the core suite runs without it.
"""

from pathlib import Path
from types import ModuleType

import pytest

from app.config import Config
from app.legacy import missing_dependencies
from app.models.project import ProjectManager
from app.models.task import TaskManager

LEGACY_AVAILABLE = not missing_dependencies()
TESTS_DIR = Path(__file__).resolve().parent
# Top-level test modules that need no legacy dependency; every other one does.
CORE_TEST_MODULES = frozenset({
    "test_core_isolation.py",
    "test_openai_chat_compat.py",
})


def _is_legacy(path: Path) -> bool:
    return path.parent == TESTS_DIR and path.name not in CORE_TEST_MODULES


class _SkippedModule(pytest.Module):
    """A legacy test module reported as skipped instead of failing to import."""

    def _getobj(self):
        # pytest-asyncio reads ``.obj``, which would import the real module.
        return ModuleType(self.path.stem)

    def collect(self):
        pytest.skip("legacy extra not installed (uv sync --extra legacy)",
                    allow_module_level=True)


def pytest_pycollect_makemodule(module_path, parent):
    if not LEGACY_AVAILABLE and _is_legacy(module_path):
        return _SkippedModule.from_parent(parent, path=module_path)
    return None


def pytest_collection_modifyitems(items):
    for item in items:
        if _is_legacy(item.path):
            item.add_marker(pytest.mark.legacy)


@pytest.fixture(autouse=True)
def isolated_uploads(request, tmp_path_factory, monkeypatch):
    uploads = tmp_path_factory.mktemp("isolated-uploads")
    simulations = str(uploads / "simulations")
    legacy = request.node.get_closest_marker("legacy") is not None
    monkeypatch.setattr(Config, "ENABLE_LEGACY", legacy)
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(uploads))
    monkeypatch.setattr(Config, "LAB_DB_PATH", str(uploads / "lab" / "lab.sqlite3"))
    monkeypatch.setattr(Config, "OASIS_SIMULATION_DATA_DIR", simulations)
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(uploads / "projects"))
    monkeypatch.setattr(TaskManager, "TASKS_DIR", str(uploads / "tasks"), raising=False)
    if LEGACY_AVAILABLE:
        from app.services.report_agent import ReportManager
        from app.services.simulation_manager import SimulationManager
        from app.services.simulation_runner import SimulationRunner

        monkeypatch.setattr(ReportManager, "REPORTS_DIR", str(uploads / "reports"))
        monkeypatch.setattr(SimulationManager, "SIMULATION_DATA_DIR", simulations)
        monkeypatch.setattr(SimulationRunner, "RUN_STATE_DIR", simulations)
    TaskManager()._tasks.clear()
    return uploads
