"""Runs the real backend for end-to-end tests with every storage path in LAB_E2E_DIR.

The backend code is used unchanged; only its configuration is redirected, so no
test run can read or write backend/uploads, backend/data or backend/logs.
Needs LAB_E2E_DIR, FLASK_PORT and FRONTEND_PORT.
"""

import logging
import logging.handlers
import os
import sys
from pathlib import Path

root = Path(os.environ["LAB_E2E_DIR"]).resolve()
uploads = root / "uploads"
uploads.mkdir(parents=True, exist_ok=True)

# Set before app.config loads the project's .env, which never overrides them
os.environ.update({
    "LAB_DB_PATH": str(root / "data" / "lab.sqlite3"), "SOCIMORROW_PROVIDER": "offline",
    "SOCIMORROW_USERNAME": "", "SOCIMORROW_PASSWORD": "", "SOCIMORROW_ALLOWED_ORIGINS":
    f"http://127.0.0.1:{os.environ['FRONTEND_PORT']}", "ZEP_API_KEY": "", "LLM_API_KEY": "",
    "FLASK_DEBUG": "false", "SOCIMORROW_ENABLE_LEGACY": "false", "RATE_LIMIT_EXPENSIVE": "1000/60",
})
# No log files inside the repository
logging.handlers.RotatingFileHandler = lambda *args, **kwargs: logging.NullHandler()
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.config import Config  # noqa: E402

Config.UPLOAD_FOLDER = str(uploads)
Config.OASIS_SIMULATION_DATA_DIR = str(uploads / "simulations")

# With the legacy pipeline disabled (as here) none of these write anything; they
# are redirected too in case it ever starts. Skipped when its extra is absent.
try:
    from app.models.project import ProjectManager
    from app.models.task import TaskManager
    from app.services.report_agent import ReportManager
    from app.services.simulation_manager import SimulationManager
    from app.services.simulation_runner import SimulationRunner
except ImportError:
    pass
else:
    ProjectManager.PROJECTS_DIR = str(uploads / "projects")
    TaskManager.TASKS_DIR = str(uploads / "tasks")
    ReportManager.REPORTS_DIR = str(uploads / "reports")
    SimulationManager.SIMULATION_DATA_DIR = str(uploads / "simulations")
    SimulationRunner.RUN_STATE_DIR = str(uploads / "simulations")

from app import create_app  # noqa: E402

create_app().run(host="127.0.0.1", port=int(os.environ["FLASK_PORT"]), threaded=True,
                 use_reloader=False)
