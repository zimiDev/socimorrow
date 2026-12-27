"""Process shutdown: stop accepting lab runs, checkpoint the active ones, then exit."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading

logger = logging.getLogger("socimorrow.lifecycle")

DEFAULT_TIMEOUT = 20.0

_shutting_down = threading.Event()


def is_shutting_down() -> bool:
    return _shutting_down.is_set()


def shutdown_timeout() -> float:
    try:
        return max(0.0, float(os.environ.get("SHUTDOWN_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def _on_sigterm(signum, frame) -> None:
    if _shutting_down.is_set():
        return  # already draining; the drain has its own timeout
    _shutting_down.set()
    sys.exit(0)  # unwinds the server loop


def install_signal_handler() -> None:
    """Call before ``create_app``, so the legacy cleanup handler, if any, chains to it.

    In a container Python is PID 1, where an unhandled SIGTERM is ignored.
    """
    signal.signal(signal.SIGTERM, _on_sigterm)


def drain(timeout: float | None = None) -> None:
    """Checkpoint and release the active lab runs; they resume at the next start."""
    _shutting_down.set()
    lab = sys.modules.get(f"{__package__}.lab")
    if lab is None:
        return
    logger.info("shutting down: checkpointing active lab runs")
    lab.shutdown(shutdown_timeout() if timeout is None else timeout)
    logger.info("shutdown complete")


def reset() -> None:
    """For tests."""
    _shutting_down.clear()
