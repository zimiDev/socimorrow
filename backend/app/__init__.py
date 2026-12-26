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
    # Flask >= 2.3 uses app.json.ensure_ascii; older versions use the JSON_AS_ASCII setting
    if hasattr(app, 'json') and hasattr(app.json, 'ensure_ascii'):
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
    
    # Register simulation process cleanup (ensures all simulation processes are terminated on shutdown)
    from .services.simulation_runner import SimulationRunner
    SimulationRunner.register_cleanup()
    if should_log_startup:
        logger.info("Simulation process cleanup function registered")
    
    # Close out whatever a previous backend process left "in progress"
    if not is_reloader_parent():
        from .services.reconcile import reconcile_on_startup
        reconcile_on_startup()
    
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
    from .api import graph_bp, simulation_bp, report_bp
    app.register_blueprint(graph_bp, url_prefix='/api/graph')
    app.register_blueprint(simulation_bp, url_prefix='/api/simulation')
    app.register_blueprint(report_bp, url_prefix='/api/report')
    from .api.lab import lab_bp
    app.register_blueprint(lab_bp, url_prefix='/api/lab')
    
    # Health check
    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'SociMorrow Backend'}
    
    if should_log_startup:
        logger.info("SociMorrow Backend started")
    
    return app

