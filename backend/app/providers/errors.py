"""Provider errors. Messages are fixed strings: they never carry response bodies or keys."""

from __future__ import annotations

import email.utils
import math
import time
from typing import Mapping, Optional


class ProviderError(Exception):
    def __init__(self, message: str, *, provider: str = "", status: Optional[int] = None):
        super().__init__(message)
        self.provider = provider
        self.status = status


class ProviderTimeout(ProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, message: str, *, retry_after: Optional[float] = None, **kwargs):
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class AuthError(ProviderError):
    pass


class InvalidResponse(ProviderError):
    pass


class BudgetExceeded(ProviderError):
    pass


def parse_retry_after(headers: Optional[Mapping[str, str]]) -> Optional[float]:
    """Seconds to wait from ``retry-after-ms`` / ``Retry-After`` (seconds or HTTP date)."""

    if not headers:
        return None
    millis = headers.get("retry-after-ms")
    value, scale = (millis, 0.001) if millis else (headers.get("retry-after"), 1.0)
    if not value:
        return None
    try:
        seconds = float(value) * scale
    except ValueError:
        try:
            seconds = email.utils.parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def error_for_status(status: int, headers: Optional[Mapping[str, str]], provider: str) -> ProviderError:
    kwargs = {"provider": provider, "status": status}
    if status in (401, 403):
        return AuthError(f"{provider} rejected the credentials (HTTP {status})", **kwargs)
    if status == 408:
        return ProviderTimeout(f"{provider} request timed out (HTTP 408)", **kwargs)
    if status == 429:
        return RateLimited(
            f"{provider} rate limit (HTTP 429)", retry_after=parse_retry_after(headers), **kwargs
        )
    error = ProviderError(f"{provider} request failed (HTTP {status})", **kwargs)
    error.retry_after = parse_retry_after(headers)
    return error
