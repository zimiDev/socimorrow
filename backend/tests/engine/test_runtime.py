import asyncio

import pytest

from app.engine import AsyncPolicy, Decision, RuleBehavior, RunStatus

from .helpers import engine, population


class FakeLLM:
    """Stands in for a language-model policy: async, variable latency, reports usage."""

    is_llm = True

    def __init__(self, delay=0.001, tokens=10, cost=0.01):
        self.delay, self.tokens, self.cost = delay, tokens, cost
        self.running = self.peak = self.calls = 0

    async def adecide(self, context, rng):
        self.calls += 1
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            # later submissions finish first
            await asyncio.sleep(self.delay * (rng.next_u32() % 5))
        finally:
            self.running -= 1
        return Decision(action="post", stance=context.opinion, text=context.agent_id,
                        generated_by="llm", tokens=self.tokens, cost=self.cost)


def llm_population(size=30):
    return population(size=size, groups=[{"name": "g", "policy": "llm",
                                          "traits": {"activity": {"type": "fixed", "value": 1.0}}}])


def run(policy, ticks=2, **kwargs):
    eng = engine(llm_population(), ticks=ticks, policies={"llm": policy}, **kwargs)
    return eng, eng.run_sync()


def test_concurrency_limit_and_deterministic_order():
    fast, slow = FakeLLM(delay=0.0), FakeLLM(delay=0.002)
    _, a = run(fast, concurrency=1)
    eng, b = run(slow, concurrency=4)
    assert slow.peak == 4 and fast.peak == 1
    assert a.log_hash == b.log_hash
    assert b.summary["totals"]["llm_calls"] == slow.calls
    assert b.summary["totals"]["llm_tokens"] == 10 * slow.calls
    assert eng.manifest()["uses_llm"] and not eng.manifest()["deterministic"]


@pytest.mark.parametrize("limits, resource", [
    ({"max_llm_calls": 5}, "llm_calls"), ({"max_tokens": 25}, "tokens"), ({"max_cost": 0.025}, "cost"),
])
def test_llm_budgets(limits, resource):
    policy = FakeLLM()
    eng, result = run(policy, governor=limits, concurrency=3)
    assert result.status is RunStatus.CANCELLED and resource in result.error
    assert policy.calls <= 8 and policy.running == 0
    assert any(e.kind == "budget_exceeded" for e in eng.events)


def test_timeout_becomes_ignore():
    eng, result = run(FakeLLM(delay=1.0), ticks=1, agent_timeout=0.01)
    assert result.status is RunStatus.COMPLETED
    acts = [e.payload for e in eng.events if e.kind == "agent_act"]
    assert any(a.get("error") == "timeout" and a["action"] == "ignore" for a in acts)


def test_provider_error_policy():
    class Broken(FakeLLM):
        async def adecide(self, context, rng):
            raise ValueError("provider down")

    assert run(Broken(), ticks=1)[1].status is RunStatus.FAILED
    assert run(Broken(), ticks=1, on_agent_error="ignore")[1].status is RunStatus.COMPLETED


def test_cancel_while_decisions_in_flight():
    class Hanging(FakeLLM):
        async def adecide(self, context, rng):
            await asyncio.sleep(30)

    eng = engine(llm_population(), policies={"llm": Hanging()})

    async def scenario():
        task = asyncio.create_task(eng.run())
        await asyncio.sleep(0.05)
        eng.cancel()
        return await asyncio.wait_for(task, 2)

    result = asyncio.run(scenario())
    assert result.status is RunStatus.CANCELLED and result.ticks_completed == 0


def test_async_wrapper_matches_inline_rules():
    pop = population()
    inline = engine(pop).run_sync()
    wrapped = engine(pop, policies={"rule": AsyncPolicy(RuleBehavior())}, concurrency=5).run_sync()
    assert inline.log_hash == wrapped.log_hash
