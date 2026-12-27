"""Runs the real backend for end-to-end tests with every storage path in LAB_E2E_DIR.

SOCIMORROW_DATA_DIR moves the backend's storage to the scratch directory, so no
test run can read or write backend/uploads, backend/data or backend/logs.
Needs LAB_E2E_DIR, FLASK_PORT and FRONTEND_PORT.
"""

import os
import sys
from pathlib import Path

root = Path(os.environ["LAB_E2E_DIR"]).resolve()

# Set before app.config loads the project's .env, which never overrides them.
# The empty LAB_DB_PATH and LOG_DIR leave both under SOCIMORROW_DATA_DIR.
os.environ.update({
    "SOCIMORROW_DATA_DIR": str(root), "LAB_DB_PATH": "", "LOG_DIR": "",
    "SOCIMORROW_PROVIDER": "offline", "SOCIMORROW_USERNAME": "", "SOCIMORROW_PASSWORD": "",
    "SOCIMORROW_ALLOWED_ORIGINS": f"http://127.0.0.1:{os.environ['FRONTEND_PORT']}",
    "ZEP_API_KEY": "", "LLM_API_KEY": "", "FLASK_DEBUG": "false",
    "SOCIMORROW_ENABLE_LEGACY": "false", "RATE_LIMIT_EXPENSIVE": "1000/60",
})
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app import create_app  # noqa: E402

create_app().run(host="127.0.0.1", port=int(os.environ["FLASK_PORT"]), threaded=True,
                 use_reloader=False)
