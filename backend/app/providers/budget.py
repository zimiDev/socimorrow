"""Call/token/cost budget and a concurrency limiter."""

from __future__ import annotations

import asyncio
import threading
import weakref
from contextlib import asynccontextmanager, contextmanager
from typing import Optional, Protocol

from .errors import BudgetExceeded


class BudgetHook(Protocol):
    def check_call(self) -> None:
        """Raise to refuse the next request (called before every attempt)."""

    def charge(self, tokens_in: int, tokens_out: int, cost: Optional[float]) -> None:
        """Account a successful request. ``cost`` is None when no price is configured."""


class Budget:
    """Thread-safe limits. ``None`` means unlimited.

    Token and cost limits are checked before a call, so calls already in flight
    can overshoot them. A cost limit cannot be enforced without prices: after the
    first unpriced call that used tokens, further calls are refused.
    """

    def __init__(self, max_calls: Optional[int] = None, max_tokens: Optional[int] = None,
                 max_cost: Optional[float] = None):
        self.max_calls, self.max_tokens, self.max_cost = max_calls, max_tokens, max_cost
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.cost = 0.0
        self.unpriced_calls = 0
        self._lock = threading.Lock()

    def check_call(self) -> None:
        with self._lock:
            if self.max_calls is not None and self.calls >= self.max_calls:
                raise BudgetExceeded("call budget exhausted")
            if self.max_tokens is not None and self.tokens_in + self.tokens_out >= self.max_tokens:
                raise BudgetExceeded("token budget exhausted")
            if self.max_cost is not None:
                if self.unpriced_calls:
                    raise BudgetExceeded("cost budget cannot be enforced: price unknown")
                if self.cost >= self.max_cost:
                    raise BudgetExceeded("cost budget exhausted")
            self.calls += 1

    def charge(self, tokens_in: int, tokens_out: int, cost: Optional[float]) -> None:
        with self._lock:
            self.tokens_in += tokens_in
            self.tokens_out += tokens_out
            if cost is not None:
                self.cost += cost
            elif tokens_in or tokens_out:
                self.unpriced_calls += 1


class ConcurrencyLimiter:
    """``slot`` bounds requests across all threads; ``async_slot`` queues coroutines per loop."""

    def __init__(self, limit: int = 4):
        if limit < 1:
            raise ValueError("concurrency limit must be at least 1")
        self.limit = limit
        self._threads = threading.BoundedSemaphore(limit)
        self._loops: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
        self._lock = threading.Lock()

    @contextmanager
    def slot(self):
        with self._threads:
            yield

    @asynccontextmanager
    async def async_slot(self):
        loop = asyncio.get_running_loop()
        with self._lock:
            semaphore = self._loops.get(loop)
            if semaphore is None:
                semaphore = self._loops[loop] = asyncio.Semaphore(self.limit)
        async with semaphore:
            yield
