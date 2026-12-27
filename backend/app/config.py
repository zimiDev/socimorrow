"""\nConfiguration management\nLoads configuration from the .env file in the project root\n"""

import os
import secrets
from dotenv import load_dotenv

from .runtime import data_path, env_flag

# Load the .env file from the project root
# Path: SociMorrow/.env (relative to backend/app/config.py)
project_root_env = os.path.join(os.path.dirname(__file__), '../../.env')

if os.path.exists(project_root_env):
    load_dotenv(project_root_env, override=False)
else:
    # If there is no .env in the root, try loading environment variables (for production)
    load_dotenv(override=False)


class Config:
    """Flask configuration class"""
    
    # Flask settings
    SECRET_KEY = os.environ.get('SECRET_KEY', secrets.token_hex(32))
    DEBUG = env_flag('FLASK_DEBUG')
    
    # Optional single-operator HTTP Basic authentication. Never expose an unauthenticated instance.
    ACCESS_USERNAME = os.environ.get('SOCIMORROW_USERNAME', '')
    ACCESS_PASSWORD = os.environ.get('SOCIMORROW_PASSWORD', '')
    _FRONTEND_PORT = os.environ.get('FRONTEND_PORT', '3000')
    ALLOWED_ORIGINS = tuple(x.strip().rstrip('/') for x in os.environ.get(
        'SOCIMORROW_ALLOWED_ORIGINS',
        f'http://localhost:{_FRONTEND_PORT},http://127.0.0.1:{_FRONTEND_PORT}'
    ).split(',') if x.strip())

    # Optional MiroFish-derived pipeline (needs the "legacy" extra; docs/legacy.md)
    ENABLE_LEGACY = env_flag('SOCIMORROW_ENABLE_LEGACY')
    # AGPL section 13: where network users get the source. Forks point this at their own.
    # Only http(s) is accepted: the value becomes a link in the UI.
    SOURCE_URL = os.environ.get('SOCIMORROW_SOURCE_URL', '').strip()
    if not SOURCE_URL.startswith(('https://', 'http://')):
        SOURCE_URL = 'https://github.com/zimiDev/socimorrow'

    # LLM settings (OpenAI format; legacy pipeline)
    LLM_API_KEY = os.environ.get('LLM_API_KEY')
    LLM_BASE_URL = os.environ.get('LLM_BASE_URL', 'https://api.openai.com/v1')
    LLM_MODEL_NAME = os.environ.get('LLM_MODEL_NAME', 'gpt-4o-mini')
    
    LLM_TIMEOUT_SECONDS = float(os.environ.get('LLM_TIMEOUT_SECONDS', '120'))
    LLM_MAX_RETRIES = int(os.environ.get('LLM_MAX_RETRIES', '2'))
    # Output cap for persona and simulation-config generation calls
    LLM_MAX_OUTPUT_TOKENS = int(os.environ.get('LLM_MAX_OUTPUT_TOKENS', '8192'))

    # Extra Host header values to accept (comma-separated). localhost, 127.0.0.1,
    # [::1] and the hosts of SOCIMORROW_ALLOWED_ORIGINS are always accepted.
    # Not named TRUSTED_HOSTS: Flask would enforce that key on /health too.
    ALLOWED_HOSTS = tuple(
        x.strip() for x in os.environ.get('TRUSTED_HOSTS', '').split(',') if x.strip()
    )

    # Request bounds
    MAX_ROUNDS_LIMIT = int(os.environ.get('MAX_ROUNDS_LIMIT', '1000'))
    MAX_FILE_SIZE = int(os.environ.get('MAX_FILE_SIZE_MB', '20')) * 1024 * 1024
    MAX_PDF_PAGES = int(os.environ.get('MAX_PDF_PAGES', '300'))
    MAX_EXTRACTED_CHARS = int(os.environ.get('MAX_EXTRACTED_CHARS', '2000000'))

    # Zep settings
    ZEP_API_KEY = os.environ.get('ZEP_API_KEY')
    
    # AI Decision Lab (native engine; needs no API keys)
    LAB_DB_PATH = os.environ.get('LAB_DB_PATH') or data_path('data', 'lab.sqlite3')
    LAB_MAX_AGENTS = int(os.environ.get('LAB_MAX_AGENTS', '5000'))
    LAB_MAX_TICKS = int(os.environ.get('LAB_MAX_TICKS', '500'))
    LAB_MAX_REPLICATES = int(os.environ.get('LAB_MAX_REPLICATES', '30'))
    LAB_MAX_SCENARIOS = int(os.environ.get('LAB_MAX_SCENARIOS', '50'))
    LAB_MAX_CONCURRENT_RUNS = int(os.environ.get('LAB_MAX_CONCURRENT_RUNS', '2'))
    LAB_MAX_QUEUED_RUNS = int(os.environ.get('LAB_MAX_QUEUED_RUNS', '500'))
    LAB_CHECKPOINT_EVERY = int(os.environ.get('LAB_CHECKPOINT_EVERY', '5'))
    # Per-run language-model budgets (used only by runs with agent_policy "llm")
    LAB_MAX_LLM_CALLS = int(os.environ.get('LAB_MAX_LLM_CALLS', '1000'))
    LAB_MAX_TOKENS = int(os.environ.get('LAB_MAX_TOKENS', '1000000'))
    LAB_MAX_COST = float(os.environ['LAB_MAX_COST']) if os.environ.get('LAB_MAX_COST') else None

    # File upload settings
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50MB
    UPLOAD_FOLDER = data_path('uploads')
    ALLOWED_EXTENSIONS = {'pdf', 'md', 'txt', 'markdown'}
    
    # Text processing settings
    DEFAULT_CHUNK_SIZE = 500  # default chunk size
    DEFAULT_CHUNK_OVERLAP = 50  # default overlap size
    
    # OASIS simulation settings
    OASIS_SIMULATION_DATA_DIR = data_path('uploads', 'simulations')
    
    @classmethod
    def validate(cls) -> list[str]:
        """Validate required configuration"""
        errors: list[str] = []
        if bool(cls.ACCESS_USERNAME) != bool(cls.ACCESS_PASSWORD):
            errors.append("Set both SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD, or neither for local use.")
        # LLM_API_KEY and ZEP_API_KEY are needed only by the legacy pipeline,
        # whose routes answer 503 without them (see api/guards.py and legacy.py).
        if cls.ENABLE_LEGACY and os.environ.get("ZEP_API_URL"):
            errors.append("ZEP_API_URL is not supported; SociMorrow connects only to Zep Cloud")
        if cls.DEBUG:
            import warnings
            warnings.warn("Flask DEBUG mode is enabled. Do not use in production.", RuntimeWarning)
        return errors
