"""Environment flags shared by the app factory, entry point and cleanup hooks."""

import ipaddress
import os


BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_path(*parts: str) -> str:
    """A storage path under SOCIMORROW_DATA_DIR (default: the backend directory)."""
    root = os.environ.get("SOCIMORROW_DATA_DIR")
    return os.path.join(os.path.abspath(root) if root else BACKEND_DIR, *parts)


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def reloader_enabled() -> bool:
    """The Werkzeug reloader is opt-in: it restarts the server under simulations."""

    return env_flag("FLASK_DEBUG") and env_flag("FLASK_USE_RELOADER")


def is_reloader_parent() -> bool:
    """The file-watching parent serves nothing and must not touch run state."""

    return reloader_enabled() and os.environ.get("WERKZEUG_RUN_MAIN") != "true"


def is_loopback(host: str) -> bool:
    host = host.strip().lower().strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # "" and unknown names may listen beyond this machine


def bind_error(host: str, *, authenticated: bool, debug: bool) -> str | None:
    """Why the development server must not listen on ``host``, or None."""
    if is_loopback(host):
        return None
    if debug:
        return "FLASK_DEBUG exposes a debugger; it is only allowed on a loopback FLASK_HOST."
    if not authenticated and not env_flag("SOCIMORROW_ALLOW_UNAUTHENTICATED"):
        return (f"Refusing to listen on {host!r} without a login. Set SOCIMORROW_USERNAME and "
                "SOCIMORROW_PASSWORD, or SOCIMORROW_ALLOW_UNAUTHENTICATED=true to accept the risk.")
    return None
