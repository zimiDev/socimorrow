"""
SociMorrow Backend entry point
"""

import os
import sys

# Fix garbled non-ASCII text in the Windows console: set UTF-8 encoding before all imports
if sys.platform == 'win32':
    # Set environment variables so Python uses UTF-8
    os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    # Reconfigure the standard output streams to UTF-8
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from app.config import Config
from app.lifecycle import drain, install_signal_handler
from app.runtime import bind_error, is_loopback, reloader_enabled


def main():
    """Main function"""
    # Validate configuration
    errors = Config.validate()
    if errors:
        print("Configuration errors:")
        for err in errors:
            print(f"  - {err}")
        print("\nPlease check the settings in your .env file")
        sys.exit(1)
    
    # Checkpoint lab runs on SIGTERM; registered before the app so legacy cleanup chains to it
    install_signal_handler()

    # Create the application
    app = create_app()
    
    # Get runtime configuration
    host = os.environ.get('FLASK_HOST', '127.0.0.1')
    port = int(os.environ.get('FLASK_PORT', 5001))
    debug = Config.DEBUG
    
    authenticated = bool(Config.ACCESS_USERNAME and Config.ACCESS_PASSWORD)
    if error := bind_error(host, authenticated=authenticated, debug=debug):
        sys.exit(error)
    if not authenticated and not is_loopback(host):
        print(f"WARNING: listening on {host!r} without a login; anyone who can reach it has full control.")

    # Start the server
    # The reloader restarts the server (and so ends simulations); opt in with
    # FLASK_USE_RELOADER=true.
    try:
        app.run(host=host, port=port, debug=debug, threaded=True,
                use_reloader=reloader_enabled())
    finally:
        drain()


if __name__ == '__main__':
    main()

