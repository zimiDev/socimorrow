import asyncio
import threading
import time

import pytest

from app.providers import (Budget, BudgetExceeded, ConcurrencyLimiter, Message, PriceTable,
                           ProviderError, ProviderTimeout, RateLimited, RetryPolicy, UsageLedger)
from app.providers.base import BaseProvider, RawReply
from app.providers.errors import error_for_status, parse_retry_after


class Fake(BaseProvider):
    name = "fake"

    def __init__(self, replies=("ok",), delay=0.0, **kwargs):
        super().__init__("m", **kwargs)
        self.replies, self.delay, self.calls = list(replies), delay, 0
        self.active = self.peak = 0
        self.lock = threading.Lock()

    def _send(self, messages, **params):
        with self.lock:
            self.calls += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
            reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        time.sleep(self.delay)
        with self.lock:
            self.active -= 1
        if isinstance(reply, Exception):
            raise reply
        return RawReply(reply, 1000, 500, "stop")


ASK = [Message("user", "q")]


def policy(sleeps, **kwargs):
    kwargs.setdefault("jitter", 0)
    return RetryPolicy(sleep=sleeps.append, **kwargs)


def test_backoff_doubles_and_caps():
    sleeps = []
    provider = Fake([ProviderTimeout("t")], retry=policy(
        sleeps, max_attempts=5, base_delay=1, max_delay=5))
    with pytest.raises(ProviderTimeout):
        provider.complete(ASK)
    assert sleeps == [1, 2, 4, 5] and provider.calls == 5


def test_jitter_is_seedable_and_bounded():
    first = [RetryPolicy(seed=3, base_delay=1).delay(n) for n in (1, 2, 3)]
    assert first == [RetryPolicy(seed=3, base_delay=1).delay(n) for n in (1, 2, 3)]
    assert all(2 ** i * 0.5 <= value <= 2 ** i for i, value in enumerate(first))


def test_retry_after_honoured_and_too_long_is_not_retried():
    sleeps = []
    provider = Fake([RateLimited("r", retry_after=9.0), "ok"], retry=policy(sleeps))
    assert provider.complete(ASK).text == "ok" and sleeps == [9.0]
    provider = Fake([RateLimited("r", retry_after=999.0), "ok"], retry=policy(sleeps))
    with pytest.raises(RateLimited):
        provider.complete(ASK)
    assert provider.calls == 1


@pytest.mark.parametrize("status,calls", [(408, 3), (429, 3), (500, 3), (529, 3), (400, 1),
                                          (401, 1), (404, 1)])
def test_only_transient_statuses_retry(status, calls):
    provider = Fake([error_for_status(status, {}, "fake")], retry=policy([]))
    with pytest.raises(ProviderError):
        provider.complete(ASK)
    assert provider.calls == calls


def test_retry_after_parsing():
    assert parse_retry_after({"retry-after-ms": "1500"}) == 1.5
    assert parse_retry_after({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}) == 0
    assert parse_retry_after({"retry-after": "soon"}) is None
    assert parse_retry_after({"retry-after": "nan"}) is None


def test_call_and_token_budgets():
    provider = Fake(budget=Budget(max_calls=2))
    provider.complete(ASK)
    provider.complete(ASK)
    with pytest.raises(BudgetExceeded):
        provider.complete(ASK)
    assert provider.calls == 2

    provider = Fake(budget=Budget(max_tokens=1500))
    provider.complete(ASK)
    with pytest.raises(BudgetExceeded):
        provider.complete(ASK)


def test_retries_and_repair_consume_call_budget():
    provider = Fake([ProviderTimeout("t")], budget=Budget(max_calls=2), retry=policy([]))
    with pytest.raises(BudgetExceeded):
        provider.complete(ASK)
    provider = Fake(["nope"], budget=Budget(max_calls=1))
    with pytest.raises(BudgetExceeded):
        provider.complete(ASK, schema={"type": "object"})


def test_cost_budget():
    prices = PriceTable({"m": {"input": 1000, "output": 2000}})  # 2.0 per call
    budget = Budget(max_cost=2.0)
    provider = Fake(budget=budget, prices=prices)
    provider.complete(ASK)
    assert budget.cost == pytest.approx(2.0)
    with pytest.raises(BudgetExceeded):
        provider.complete(ASK)

    unpriced = Fake(budget=Budget(max_cost=100))
    unpriced.complete(ASK)
    with pytest.raises(BudgetExceeded, match="price unknown"):
        unpriced.complete(ASK)


def test_thread_concurrency_limit():
    provider = Fake(delay=0.02, limiter=ConcurrencyLimiter(2))
    threads = [threading.Thread(target=provider.complete, args=(ASK,)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert provider.calls == 8 and provider.peak == 2


def test_async_concurrency_limit_and_reuse_across_loops():
    provider = Fake(delay=0.02, limiter=ConcurrencyLimiter(3))

    async def main():
        return await asyncio.gather(*(provider.acomplete(ASK) for _ in range(9)))

    assert len(asyncio.run(main())) == 9
    assert len(asyncio.run(main())) == 9
    assert provider.peak == 3


def test_pricing_unknown_is_none():
    assert PriceTable().cost("openai", "m", 10, 10) is None
    assert PriceTable.from_env({}, "m").cost("openai", "m", 10, 10) is None
    env = {"LLM_PRICE_INPUT_PER_MTOK": "1", "LLM_PRICE_OUTPUT_PER_MTOK": "3"}
    assert PriceTable.from_env(env, "m").cost("openai", "m", 1_000_000, 1_000_000) == 4
    env = {"SOCIMORROW_PRICES": '{"openai/m": {"input": 2, "output": 0}}'}
    assert PriceTable.from_env(env).cost("openai", "m", 500_000, 0) == 1
    assert PriceTable.from_env(env).cost("gemini", "m", 1, 1) is None
    for bad in ('{"m": {"input": -1, "output": 1}}', '{"m": {"input": 1}}', "nope"):
        with pytest.raises(ValueError):
            PriceTable.from_env({"SOCIMORROW_PRICES": bad})


def test_ledger_aggregates():
    ledger = UsageLedger()
    for number in range(1, 21):
        ledger.record(provider="p", model="m", stage="a" if number <= 10 else "b",
                      prompt_tokens=1, completion_tokens=2, cost=0.5, latency_s=float(number),
                      ok=True)
    result = ledger.aggregate()
    assert result["totals"]["calls"] == 20
    assert result["totals"]["cost"] == 10.0
    assert (result["totals"]["latency_p50_s"], result["totals"]["latency_p95_s"]) == (10.0, 19.0)
    assert result["by_stage"]["b"]["completion_tokens"] == 20
    ledger.record(provider="p", model="m", stage="b", prompt_tokens=1, completion_tokens=1,
                  cost=None, latency_s=1.0, ok=True)
    assert ledger.aggregate()["totals"]["cost"] is None
    assert ledger.aggregate()["totals"]["known_cost"] == 10.0
    assert UsageLedger().aggregate()["totals"]["latency_p50_s"] is None


def test_ledger_stage_label():
    ledger = UsageLedger()
    Fake(ledger=ledger).complete(ASK, stage="agent_turn")
    assert ledger.records()[0]["stage"] == "agent_turn"
