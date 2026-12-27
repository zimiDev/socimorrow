"""
SociMorrow Backend - Flask application factory
"""

import os
import re
import time
import uuid
import warnings

# Suppress multiprocessing resource_tracker warnings (from third-party libraries such as transformers)
# Must be set before all other imports
warnings.filterwarnings("ignore", message=".*resource_tracker.*")

# Everything else is imported inside create_app so that ``import app.engine``
# stays free of Flask and the legacy stack.

_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
PROBE_PATHS = ("/health", "/ready")


def _register_request_logging(app):
    """X-Request-ID and one access line per request: no bodies, headers or query."""
    import logging

    from flask import g, request

    from .utils.logger import request_id_var

    access = logging.getLogger("socimorrow.request")

    @app.before_request
    def start_request():
        incoming = request.headers.get("X-Request-ID", "")
        g.request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        g.started = time.monotonic()
        request_id_var.set(g.request_id)

    @app.after_request
    def finish_request(response):
        response.headers["X-Request-ID"] = g.get("request_id", "")
        path = "".join(c if c.isprintable() else "?" for c in request.path)[:300]
        duration = round((time.monotonic() - g.get("started", time.monotonic())) * 1000, 1)
        probe = request.path in PROBE_PATHS and response.status_code < 400
        access.log(logging.DEBUG if probe else logging.INFO, "%s %s %s %.1fms",
                   request.method, path, response.status_code, duration,
                   extra={"method": request.method, "path": path,
                          "status": response.status_code, "duration_ms": duration})
        return response

    @app.teardown_request
    def forget_request(_error):
        request_id_var.set(None)


def create_app(config_class=None):
    """Flask application factory"""
    from flask import Flask, request

    from .config import Config
    from .runtime import is_reloader_parent
    from .security import configure_security
    from .utils.logger import setup_logger

    config_class = config_class or Config
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # JSON encoding: show non-ASCII characters directly (instead of \uXXXX)
    app.json.ensure_ascii = False
    
    # Set up logging
    logger = setup_logger('socimorrow')
    
    # Print startup info only in the reloader child process (avoids printing twice in debug mode)
    is_reloader_process = os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
    debug_mode = app.config.get('DEBUG', False)
    should_log_startup = not debug_mode or is_reloader_process
    
    if should_log_startup:
        logger.info("=" * 50)
        logger.info("SociMorrow Backend starting...")
        logger.info("=" * 50)
    
    # Registered before the security checks so rejected requests are logged too
    _register_request_logging(app)

    # Enable CORS
    configure_security(app)
    
    # Resume lab runs a previous process left unfinished (only if a database exists)
    if not is_reloader_parent() and os.path.exists(app.config['LAB_DB_PATH']):
        from . import lab
        from .api.lab import settings_from
        lab.get_service(settings_from(app.config))
    
    # Register blueprints
    from . import legacy
    legacy_enabled = legacy.register(app, logger)
    if should_log_startup:
        logger.info("Legacy pipeline %s", "enabled" if legacy_enabled else "disabled")
    from .api.lab import lab_bp
    app.register_blueprint(lab_bp, url_prefix='/api/lab')
    
    # Health check
    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'SociMorrow Backend'}

    # Readiness (/health is liveness only)
    @app.route('/ready')
    def ready():
        from .health import readiness

        reasons = readiness(app.config)
        body = {'status': 'not_ready' if reasons else 'ready', 'reasons': reasons}
        return body, 503 if reasons else 200
    
    if should_log_startup:
        logger.info("SociMorrow Backend started")
    
    return app

