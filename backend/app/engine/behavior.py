"""BehaviorEngine: the rule-based policy and the policy interface.

Language-model policies are not implemented here; they plug in through
:class:`Policy` (blocking) or an object with ``async adecide`` (see :class:`AsyncPolicy`).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from .rng import PCG32

ACTIONS = ("post", "reply", "endorse", "ignore")


@dataclass
class FeedItem:
    post_id: int
    author_id: str
    stance: float
    text: str
    hop: int
    tie: float
    influence: float
    score: float


@dataclass
class DecisionContext:
    tick: int
    agent_id: str
    group: str
    demographics: dict
    traits: dict
    opinion: float  # opinion after this tick's influence update
    confidence: float
    epsilon: float
    topic: str
    feed: list[FeedItem]
    memories: list[str] = field(default_factory=list)


@dataclass
class Decision:
    action: str = "ignore"
    target: int | None = None  # post id for reply / endorse
    stance: float | None = None
    text: str = ""
    generated_by: str = "template"
    llm_calls: int = 0
    tokens: int = 0
    cost: float = 0.0
    latency: float = 0.0
    error: str | None = None


@runtime_checkable
class Policy(Protocol):
    def decide(self, context: DecisionContext, rng: PCG32) -> Decision: ...


class AsyncPolicy:
    """Run a blocking :class:`Policy` in a worker thread so it can be awaited.

    A timeout abandons the wait, but Python cannot stop the worker thread.
    """

    def __init__(self, policy: Policy) -> None:
        self.policy = policy
        self.is_llm = getattr(policy, "is_llm", False)

    async def adecide(self, context: DecisionContext, rng: PCG32) -> Decision:
        return await asyncio.to_thread(self.policy.decide, context, rng)


TEMPLATES = (
    ("I am firmly against {topic}. The downsides are too serious.",
     "No to {topic}. I do not see how this ends well.",
     "{topic} is a mistake and I will not support it."),
    ("I have doubts about {topic}.",
     "Not convinced by {topic} so far.",
     "Leaning against {topic} until the concerns are answered."),
    ("I can see both sides of {topic}.",
     "Still undecided on {topic}. I want more information.",
     "{topic}: some points for, some against."),
    ("Leaning in favour of {topic}.",
     "{topic} looks promising to me.",
     "I am cautiously positive about {topic}."),
    ("Fully behind {topic}. This is the right move.",
     "{topic} has my strong support.",
     "Yes to {topic}. The benefits are clear."),
)


def stance_bin(stance: float) -> int:
    if stance < -0.6:
        return 0
    if stance < -0.2:
        return 1
    if stance <= 0.2:
        return 2
    if stance <= 0.6:
        return 3
    return 4


def template_text(stance: float, topic: str, rng: PCG32) -> str:
    text = rng.choice(TEMPLATES[stance_bin(stance)]).format(topic=topic)
    return text[0].upper() + text[1:]


class RuleBehavior:
    """Action probabilities from traits and opinion extremity (docs/engine/models.md)."""

    is_llm = False

    def __init__(self, base_post: float = 0.08, base_reply: float = 0.10,
                 base_endorse: float = 0.30, stance_noise: float = 0.05) -> None:
        self.base_post = base_post
        self.base_reply = base_reply
        self.base_endorse = base_endorse
        self.stance_noise = stance_noise

    def probabilities(self, ctx: DecisionContext) -> dict[str, float]:
        t = ctx.traits
        extremity = abs(ctx.opinion)
        post = self.base_post * (0.5 + t["influence"]) * (0.5 + extremity) * (0.5 + ctx.confidence)
        reply = self.base_reply * (0.5 + t["openness"]) * (0.5 + extremity) if ctx.feed else 0.0
        agrees = any(abs(item.stance - ctx.opinion) < ctx.epsilon for item in ctx.feed)
        endorse = self.base_endorse * (0.5 + t["conformity"]) if agrees else 0.0
        total = post + reply + endorse
        if total > 1.0:
            post, reply, endorse = post / total, reply / total, endorse / total
        return {"post": post, "reply": reply, "endorse": endorse,
                "ignore": max(0.0, 1.0 - post - reply - endorse)}

    def decide(self, context: DecisionContext, rng: PCG32) -> Decision:
        probs = self.probabilities(context)
        action = ACTIONS[rng.weighted_index([probs[a] for a in ACTIONS])]
        if action == "ignore":
            return Decision()
        if action == "endorse":
            best = min(context.feed, key=lambda item: abs(item.stance - context.opinion))
            return Decision(action="endorse", target=best.post_id)
        target = rng.choice(context.feed).post_id if action == "reply" else None
        stance = max(-1.0, min(1.0, context.opinion + rng.gauss(0.0, self.stance_noise)))
        return Decision(action=action, target=target, stance=stance,
                        text=template_text(stance, context.topic, rng))
