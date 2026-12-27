"""Wiring for the optional legacy pipeline (MiroFish-derived graph/OASIS/Zep).

Enabled by ``SOCIMORROW_ENABLE_LEGACY=true`` with the ``legacy`` extra installed
(see docs/legacy.md). This module imports no legacy code at module level.
"""

from importlib import import_module
from importlib.util import find_spec

from flask import Blueprint, jsonify

from .runtime import is_reloader_parent
from .utils.errors import mark_public_error

# Top-level modules of the ``legacy`` extra. camel and oasis run only in the
# simulation subprocess, so importing the routes alone would not detect them.
REQUIRED_MODULES = ("zep_cloud", "camel", "oasis", "fitz")

# analytics adds its routes to the simulation and report blueprints.
_ROUTE_MODULES = ("graph", "simulation", "report", "analytics")
_PREFIXES = ("graph", "simulation", "report")


def missing_dependencies() -> list[str]:
    return [name for name in REQUIRED_MODULES if find_spec(name) is None]


def _disabled_blueprint() -> Blueprint:
    blueprint = Blueprint("legacy_disabled", __name__)

    def disabled(subpath=""):
        mark_public_error()
        return jsonify(success=False, error="legacy pipeline disabled"), 503

    for prefix in _PREFIXES:
        for rule in (f"/{prefix}", f"/{prefix}/", f"/{prefix}/<path:subpath>"):
            blueprint.add_url_rule(rule, f"{prefix}{len(rule)}", disabled,
                                   methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    return blueprint


def _start(logger) -> bool:
    """Import the legacy stack and run its process-level startup. False if unavailable."""

    missing = missing_dependencies()
    if missing:
        logger.error("Legacy pipeline requested but not installed (missing: %s). "
                     "Run: uv sync --extra legacy", ", ".join(missing))
        return False
    try:
        for name in _ROUTE_MODULES:
            import_module(f".api.{name}", __package__)
        from .services.reconcile import reconcile_on_startup
        from .services.simulation_runner import SimulationRunner
    except ImportError:
        logger.exception("Legacy pipeline requested but it failed to import")
        return False
    # Terminate simulation processes on shutdown
    SimulationRunner.register_cleanup()
    # Close out whatever a previous backend process left "in progress"
    if not is_reloader_parent():
        reconcile_on_startup()
    return True


def register(app, logger) -> bool:
    """Mount the legacy routes, or 503 stubs when disabled or unavailable."""

    if app.config.get("ENABLE_LEGACY") and _start(logger):
        from .api import graph_bp, report_bp, simulation_bp

        app.register_blueprint(graph_bp, url_prefix="/api/graph")
        app.register_blueprint(simulation_bp, url_prefix="/api/simulation")
        app.register_blueprint(report_bp, url_prefix="/api/report")
        return True
    app.register_blueprint(_disabled_blueprint(), url_prefix="/api")
    return False
