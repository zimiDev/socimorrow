"""Shared types and the request pipeline (limit, budget, retry, ledger, structured output)."""

from __future__ import annotations

import asyncio
import functools
import time
from dataclasses import asdict, dataclass, replace
from typing import Any, Optional, Protocol, Sequence, runtime_checkable

from . import structured
from .budget import BudgetHook, ConcurrencyLimiter
from .errors import AuthError, InvalidResponse, ProviderError
from .pricing import PriceTable
from .retry import RetryPolicy
from .usage import UsageLedger

DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_TOKENS = 1024


@dataclass(frozen=True)
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str

    def __post_init__(self):
        if self.role not in ("system", "user", "assistant"):
            raise ValueError(f"unknown message role: {self.role!r}")


@dataclass(frozen=True)
class Completion:
    text: str
    data: Any
    usage: dict
    latency_s: float
    model: str
    provider: str
    raw_finish_reason: Optional[str] = None


@dataclass(frozen=True)
class Capabilities:
    """``None`` means unknown."""

    json_mode: Optional[bool] = None
    tool_use: Optional[bool] = None
    vision: Optional[bool] = None
    max_context: Optional[int] = None
    streaming: Optional[bool] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RawReply:
    """What an adapter returns for one request. Token counts are None if not reported."""

    text: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    finish_reason: Optional[str] = None
    model: Optional[str] = None


@runtime_checkable
class ChatProvider(Protocol):
    name: str
    model: str

    def complete(self, messages: Sequence, *, schema: Optional[dict] = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS, temperature: Optional[float] = None,
                 timeout: Optional[float] = None) -> Completion: ...

    async def acomplete(self, messages: Sequence, *, schema: Optional[dict] = None,
                        max_tokens: int = DEFAULT_MAX_TOKENS, temperature: Optional[float] = None,
                        timeout: Optional[float] = None) -> Completion: ...

    def capabilities(self) -> Capabilities: ...


def token_count(value) -> Optional[int]:
    return value if type(value) is int and value >= 0 else None


def check_api_key(key: str, provider: str) -> str:
    """Reject keys that HTTP libraries would echo back in header-encoding errors."""

    key = (key or "").strip()
    if not key:
        raise AuthError(f"no API key configured for {provider}", provider=provider)
    if not (key.isascii() and key.isprintable()):
        raise AuthError(f"the {provider} API key contains invalid characters", provider=provider)
    return key


class BaseProvider:
    name = "base"
    base_url: Optional[str] = None
    has_key = False

    def __init__(self, model: str, *, timeout: float = DEFAULT_TIMEOUT,
                 retry: Optional[RetryPolicy] = None, limiter: Optional[ConcurrencyLimiter] = None,
                 budget: Optional[BudgetHook] = None, ledger: Optional[UsageLedger] = None,
                 prices: Optional[PriceTable] = None):
        if not model:
            raise ProviderError(f"no model configured for {self.name}", provider=self.name)
        self.model = model
        self.timeout = timeout
        self.retry = retry or RetryPolicy()
        self.limiter = limiter or ConcurrencyLimiter()
        self.budget = budget
        self.ledger = ledger if ledger is not None else UsageLedger()
        self.prices = prices or PriceTable()

    # Adapters implement these two.
    def _send(self, messages: list, *, schema: Optional[dict], max_tokens: int,
              temperature: Optional[float], timeout: float) -> RawReply:
        raise NotImplementedError

    def capabilities(self) -> Capabilities:
        return Capabilities()

    def _cost(self, tokens_in: Optional[int], tokens_out: Optional[int]) -> Optional[float]:
        if tokens_in is None or tokens_out is None:
            return None
        return self.prices.cost(self.name, self.model, tokens_in, tokens_out)

    def _attempt(self, messages, stage, **params) -> tuple[RawReply, float]:
        with self.limiter.slot():
            if self.budget:
                self.budget.check_call()
            started = time.monotonic()
            try:
                reply = self._send(messages, **params)
            except Exception as error:
                self.ledger.record(
                    provider=self.name, model=self.model, stage=stage, prompt_tokens=0,
                    completion_tokens=0, cost=None, latency_s=time.monotonic() - started,
                    ok=False, error_type=type(error).__name__)
                raise
            latency = time.monotonic() - started
        tokens_in = reply.prompt_tokens or 0
        tokens_out = reply.completion_tokens or 0
        cost = self._cost(reply.prompt_tokens, reply.completion_tokens)
        self.ledger.record(
            provider=self.name, model=self.model, stage=stage, prompt_tokens=tokens_in,
            completion_tokens=tokens_out, cost=cost, latency_s=latency, ok=True)
        if self.budget:
            self.budget.charge(tokens_in, tokens_out, cost)
        return reply, latency

    def _call(self, messages, stage, **params) -> Completion:
        reply, latency = self.retry.run(lambda: self._attempt(messages, stage, **params))
        return Completion(
            text=reply.text, data=None,
            usage={"prompt_tokens": reply.prompt_tokens or 0,
                   "completion_tokens": reply.completion_tokens or 0},
            latency_s=latency, model=reply.model or self.model, provider=self.name,
            raw_finish_reason=reply.finish_reason)

    def complete(self, messages: Sequence, *, schema: Optional[dict] = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS, temperature: Optional[float] = None,
                 timeout: Optional[float] = None, stage: str = "") -> Completion:
        conversation = [m if isinstance(m, Message) else Message(m["role"], m["content"])
                        for m in messages]
        params = {"schema": schema, "max_tokens": max_tokens, "temperature": temperature,
                  "timeout": self.timeout if timeout is None else timeout}
        if schema is None:
            return self._call(conversation, stage, **params)

        systems = sum(1 for m in conversation if m.role == "system")
        conversation.insert(systems, Message("system", structured.instruction(schema)))
        first = self._call(conversation, stage, **params)
        value, errors = structured.parse_and_validate(first.text, schema)
        if not errors:
            return replace(first, data=value)

        conversation += [Message("assistant", first.text or "(empty reply)"),
                         Message("user", structured.repair_prompt(errors))]
        second = self._call(conversation, stage, **params)
        value, errors = structured.parse_and_validate(second.text, schema)
        if errors:
            raise InvalidResponse(
                f"{self.name} did not return schema-conforming JSON after one repair: "
                + "; ".join(errors[:3]), provider=self.name)
        usage = {key: first.usage[key] + second.usage[key] for key in first.usage}
        return replace(second, data=value, usage=usage,
                       latency_s=first.latency_s + second.latency_s)

    async def acomplete(self, messages: Sequence, **kwargs) -> Completion:
        """``complete`` in a worker thread. Cancelling does not abort a request already sent."""

        async with self.limiter.async_slot():
            return await asyncio.to_thread(functools.partial(self.complete, messages, **kwargs))

    def test_connection(self, timeout: float = 10.0) -> dict:
        """One tiny request, no retries. Spends a few tokens on paid providers."""

        result = {"ok": False, "provider": self.name, "model": self.model,
                  "latency_s": None, "error": None, "message": None}
        try:
            if self.budget:
                self.budget.check_call()
            started = time.monotonic()
            self._send([Message("user", "Reply with OK.")], schema=None, max_tokens=32,
                       temperature=None, timeout=timeout)
            result.update(ok=True, latency_s=time.monotonic() - started)
        except ProviderError as error:
            result.update(error=type(error).__name__, message=str(error))
        return result
