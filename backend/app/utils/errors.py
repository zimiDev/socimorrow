"""Client-safe error reporting. Full details go to the server log only."""

import re
import sys
from typing import Optional

from flask import g, has_app_context, jsonify
from werkzeug.exceptions import HTTPException

from .ids import InvalidIdError
from .logger import get_logger

logger = get_logger('socimorrow.errors')

INTERNAL_ERROR = "An internal error occurred. Check server logs."

_PATH = re.compile(r"(?:[A-Za-z]:\\|(?<![\w:/])/)(?:[^\s\\/:'\"]+[\\/])+[^\s\\/:'\"]*")
_SECRET = re.compile(r"(?:sk-|z_|AIza|Bearer\s+)[A-Za-z0-9._\-]{10,}")


class LLMResponseError(ValueError):
    """A safe, structured error for unusable model responses."""

    def __init__(self, message: str, *, finish_reason: Optional[str] = None):
        super().__init__(message)
        # Responses read this attribute rather than str(exception).
        self.public_message = str(message)
        self.finish_reason = finish_reason


class PublicError(ValueError):
    """An error whose message we wrote ourselves and is safe to show."""

    def __init__(self, message: str):
        super().__init__(message)
        # Responses read this attribute rather than str(exception).
        self.public_message = str(message)


def sanitize_text(text, limit: int = 2000) -> str:
    """Drop tracebacks, file paths and key-like tokens from free text."""

    text = str(text).split("Traceback (most recent call last)")[0]
    text = _SECRET.sub("<redacted>", _PATH.sub("<path>", text))
    return text[:limit].rstrip()


def safe_error_message(error: BaseException, fallback: str) -> str:
    """A message for tasks, state files and responses."""

    if isinstance(error, (PublicError, LLMResponseError)):
        return str(error)
    return f"{fallback} ({type(error).__name__}); see server logs"


def mark_public_error():
    """Keep this request's 5xx ``error`` text (it must be one we wrote)."""

    if has_app_context():
        g.public_error = True


def internal_error_response():
    """Log the active exception and return a generic 500.

    Werkzeug HTTP errors raised inside a handler keep their own status.
    """

    error = sys.exc_info()[1]
    if isinstance(error, HTTPException) and error.code and error.code < 500:
        return jsonify({"success": False, "error": error.description}), error.code
    if isinstance(error, InvalidIdError):
        logger.warning("Refused unsafe identifier or path")
        return jsonify({"success": False, "error": "Invalid identifier"}), 400
    logger.exception("Request failed")
    return jsonify({"success": False, "error": INTERNAL_ERROR}), 500
