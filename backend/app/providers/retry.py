"""Exponential backoff with jitter. This is the only retry layer (SDK retries are off)."""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional, TypeVar

from .errors import ProviderError, ProviderTimeout, RateLimited

T = TypeVar("T")


def is_retryable(error: BaseException) -> bool:
    if isinstance(error, (ProviderTimeout, RateLimited)):
        return True
    if not isinstance(error, ProviderError) or error.status is None:
        return False
    return error.status in (408, 429) or error.status >= 500


@dataclass
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 0.5
    max_delay: float = 30.0
    jitter: float = 0.5
    seed: Optional[int] = None
    sleep: Callable[[float], None] = time.sleep
    _rng: random.Random = field(init=False, repr=False)
    _lock: threading.Lock = field(init=False, repr=False)

    def __post_init__(self):
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._rng = random.Random(self.seed)
        self._lock = threading.Lock()

    def delay(self, attempt: int, retry_after: Optional[float] = None) -> float:
        """Wait after failed attempt number ``attempt`` (1-based)."""

        if retry_after is not None:
            return retry_after
        raw = min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
        with self._lock:
            return raw * (1 - self.jitter * self._rng.random())

    def run(self, call: Callable[[], T]) -> T:
        for attempt in range(1, self.max_attempts + 1):
            try:
                return call()
            except ProviderError as error:
                if attempt == self.max_attempts or not is_retryable(error):
                    raise
                retry_after = getattr(error, "retry_after", None)
                # A server asking for longer than we are willing to wait is not retried early.
                if retry_after is not None and retry_after > self.max_delay:
                    raise
                self.sleep(self.delay(attempt, retry_after))
        raise AssertionError("unreachable")  # pragma: no cover
