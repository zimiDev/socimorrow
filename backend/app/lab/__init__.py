"""AI Decision Lab: the experiment-first domain layer over the native engine.

One :class:`~.services.LabService` exists per database path in a process; building
it recovers runs that a previous process left unfinished.
"""

from __future__ import annotations

import os
import threading

_services: dict = {}
_lock = threading.Lock()


def get_service(settings, **kwargs):
    from .services import LabService

    path = os.path.abspath(settings.db_path)
    with _lock:
        service = _services.get(path)
        if service is None:
            service = LabService(settings, **kwargs)
            service.runs.recover()
            _services[path] = service
        return service


def close_service(db_path: str) -> None:
    """Stop the run threads and close the database (tests, shutdown)."""
    with _lock:
        service = _services.pop(os.path.abspath(db_path), None)
    if service:
        service.close()


def shutdown(timeout: float) -> None:
    """Checkpoint every service's active runs and close the databases (process exit)."""
    with _lock:
        services = list(_services.values())
        _services.clear()
    for service in services:
        if service.runs.shutdown(timeout):
            service.store.close()  # left open if a worker is still busy
