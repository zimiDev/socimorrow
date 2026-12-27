from app.engine import DecisionContext, FeedItem, ResourceGovernor, RuleBehavior
from app.engine.rng import PCG32
from app.lab.llm_policy import LLMPolicy
from app.providers import InvalidResponse, build_provider

CONTEXT = DecisionContext(
    tick=0, agent_id="a0001", group="g", demographics={}, opinion=0.4, confidence=0.5, epsilon=0.5,
    traits=dict.fromkeys(("openness", "conformity", "activity", "influence", "stubbornness"), 0.5),
    topic="x", feed=[FeedItem(3, "a0002", 0.5, "text", 0, 1.0, 0.5, 1.0)])


class Scripted:
    """The offline provider with a fixed reply."""

    def __init__(self, reply):
        self.provider = build_provider({"provider": "offline"}, env={})
        self.name, self.model, self.prices = "offline", "rules-v1", self.provider.prices
        self.reply = reply

    def complete(self, messages, **kwargs):
        if isinstance(self.reply, Exception):
            raise self.reply
        from app.providers import Completion

        return Completion("", self.reply, {"prompt_tokens": 7, "completion_tokens": 3}, 0.1,
                          self.model, self.name)


def policy(reply, **limits):
    return LLMPolicy(Scripted(reply), ResourceGovernor(limits or None), RuleBehavior())


def test_valid_reply_is_applied_and_accounted():
    p = policy({"action": "endorse", "stance": 0.5, "text": ""})
    decision = p.decide(CONTEXT, PCG32(1))
    assert (decision.action, decision.target, decision.tokens) == ("endorse", 3, 10)
    assert decision.generated_by == "llm:offline"
    assert p.governor.usage["llm_calls"] == 1 and p.governor.usage["tokens"] == 10


def test_invalid_reply_falls_back_to_rules():
    p = policy(InvalidResponse("bad"))
    decision = p.decide(CONTEXT, PCG32(1))
    assert decision.error == "fallback:InvalidResponse" and decision.llm_calls == 1
    assert p.fallbacks == {"InvalidResponse": 1}


def test_token_budget_falls_back_without_raising():
    p = policy({"action": "post", "stance": 0.1, "text": "hi"}, max_tokens=5)
    assert p.decide(CONTEXT, PCG32(1)).action == "post"
    assert p.decide(CONTEXT, PCG32(1)).error == "fallback:budget"
