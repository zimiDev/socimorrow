"""AgentRuntime: concurrency-limited execution of agent decisions.

Results are always returned in submission (activation) order, so completion
order cannot influence the simulation.
"""

from __future__ import annotations

import asyncio
from typing import Callable

from .behavior import Decision, DecisionContext
from .governor import ResourceGovernor
from .rng import PCG32


class RunInterrupted(Exception):
    """Raised when cancellation is requested while decisions are in flight."""


class AgentRuntime:
    def __init__(self, concurrency: int = 16, timeout: float | None = 60.0,
                 on_error: str = "raise") -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if on_error not in ("raise", "ignore"):
            raise ValueError("on_error must be 'raise' or 'ignore'")
        self.concurrency = concurrency
        self.timeout = timeout
        self.on_error = on_error

    async def execute(self, jobs: list[tuple[object, DecisionContext, PCG32]],
                      governor: ResourceGovernor,
                      cancelled: Callable[[], bool] = lambda: False) -> list[Decision]:
        """``jobs`` are (policy, context, rng). Blocking policies run inline (no timeout
        possible); policies with ``adecide`` run concurrently under the limit."""
        results: list[Decision | None] = [None] * len(jobs)
        pending = []
        for n, (policy, context, rng) in enumerate(jobs):
            if hasattr(policy, "adecide"):
                pending.append(n)
                continue
            is_llm = getattr(policy, "is_llm", False)
            if is_llm:
                governor.charge("llm_calls")
            try:
                results[n] = policy.decide(context, rng)
            except Exception as exc:
                if self.on_error == "raise":
                    raise
                results[n] = Decision(error=type(exc).__name__)
            self._account(results[n], is_llm, governor)
        if pending:
            await self._execute_async(jobs, pending, results, governor, cancelled)
        return results  # type: ignore[return-value]

    async def _execute_async(self, jobs, pending, results, governor, cancelled) -> None:
        semaphore = asyncio.Semaphore(self.concurrency)

        async def one(n: int) -> None:
            policy, context, rng = jobs[n]
            is_llm = getattr(policy, "is_llm", False)
            async with semaphore:
                if is_llm:
                    governor.charge("llm_calls")
                try:
                    decision = await asyncio.wait_for(policy.adecide(context, rng), self.timeout)
                except TimeoutError:
                    decision = Decision(error="timeout", llm_calls=int(is_llm))
                except Exception as exc:
                    if self.on_error == "raise":
                        raise
                    decision = Decision(error=type(exc).__name__, llm_calls=int(is_llm))
                self._account(decision, is_llm, governor)
                results[n] = decision

        tasks = [asyncio.create_task(one(n)) for n in pending]
        try:
            waiting = set(tasks)
            while waiting:
                done, waiting = await asyncio.wait(waiting, timeout=0.05,
                                                   return_when=asyncio.FIRST_EXCEPTION)
                for task in done:
                    task.result()
                if waiting:
                    if cancelled():
                        raise RunInterrupted()
                    governor.check("wall_seconds")
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    def _account(decision: Decision, is_llm: bool, governor: ResourceGovernor) -> None:
        if not is_llm:
            return
        decision.llm_calls = max(decision.llm_calls, 1)
        if decision.llm_calls > 1:  # one call was reserved before dispatch
            governor.record("llm_calls", decision.llm_calls - 1)
        if decision.tokens:
            governor.record("tokens", decision.tokens)
        if decision.cost:
            governor.record("cost", decision.cost)
