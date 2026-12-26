"""
SociMorrow Backend - Flask application factory
"""

import os
import warnings

# Suppress multiprocessing resource_tracker warnings (from third-party libraries such as transformers)
# Must be set before all other imports
warnings.filterwarnings("ignore", message=".*resource_tracker.*")

# Everything else is imported inside create_app so that ``import app.engine``
# stays free of Flask and the legacy stack.


def create_app(config_class=None):
    """Flask application factory"""
    from flask import Flask, request

    from .config import Config
    from .runtime import is_reloader_parent
    from .security import configure_security
    from .utils.logger import setup_logger, get_logger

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
    
    # Enable CORS
    configure_security(app)
    
    # Resume lab runs a previous process left unfinished (only if a database exists)
    if not is_reloader_parent() and os.path.exists(app.config['LAB_DB_PATH']):
        from . import lab
        from .api.lab import settings_from
        lab.get_service(settings_from(app.config))
    
    # Request logging middleware
    @app.before_request
    def log_request():
        logger = get_logger('socimorrow.request')
        logger.debug(f"Request: {request.method} {request.path}")
    
    @app.after_request
    def log_response(response):
        logger = get_logger('socimorrow.request')
        logger.debug(f"Response: {response.status_code}")
        return response
    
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
    
    if should_log_startup:
        logger.info("SociMorrow Backend started")
    
    return app

