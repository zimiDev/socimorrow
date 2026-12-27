"""Scheduled interventions: validation, targeting and application."""

from __future__ import annotations

from .rng import PCG32
from .world import CAMPAIGN_AUTHOR, Post, WorldState

FIELDS = {
    "shift_opinion": {"delta", "toward", "amount"},
    "set_activity": {"value", "multiplier"},
    "inject_post": {"stance", "text", "influence", "tie", "boost"},
    "add_edges": {"edges", "followee"},
    "remove_edges": {"edges", "followee"},
    "exposure_boost": {"boost", "stance", "tolerance", "duration", "extra_slots"},
}
REQUIRED = {"inject_post": {"stance"}, "exposure_boost": {"stance"}}


def validate(spec: dict) -> dict:
    kind = spec.get("type")
    if kind not in FIELDS:
        raise ValueError(f"unknown intervention type: {kind!r}")
    unknown = set(spec) - FIELDS[kind] - {"type", "tick", "target"}
    if unknown:
        raise ValueError(f"unknown fields for {kind}: {sorted(unknown)}")
    missing = REQUIRED.get(kind, set()) - set(spec)
    if missing:
        raise ValueError(f"{kind} requires {sorted(missing)}")
    if not isinstance(spec.get("tick"), int) or spec["tick"] < 0:
        raise ValueError("intervention tick must be a non-negative integer")
    target = spec.get("target", {})
    if set(target) - {"group", "fraction", "ids"} or not 0 <= target.get("fraction", 1.0) <= 1:
        raise ValueError("target accepts group, fraction (0..1) and ids")
    if kind == "shift_opinion" and ("delta" in spec) == ("toward" in spec):
        raise ValueError("shift_opinion needs exactly one of delta or toward")
    if kind == "set_activity" and ("value" in spec) == ("multiplier" in spec):
        raise ValueError("set_activity needs exactly one of value or multiplier")
    if kind in ("add_edges", "remove_edges") and ("edges" in spec) == ("followee" in spec):
        raise ValueError(f"{kind} needs exactly one of edges or followee")
    return dict(spec)


def select_targets(world: WorldState, target: dict, rng: PCG32) -> list[int]:
    if "ids" in target:
        chosen = [world.index[a] for a in target["ids"]]
    else:
        chosen = list(range(len(world.agents)))
    if "group" in target:
        chosen = [i for i in chosen if world.agents[i].group == target["group"]]
    if "fraction" in target:
        rng.shuffle(chosen)
        chosen = chosen[: round(target["fraction"] * len(chosen))]
    return sorted(chosen)


def clip(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def apply(world: WorldState, spec: dict, tick: int, rng: PCG32) -> dict:
    """Mutate the world; returns a JSON summary for the event log."""
    kind = spec["type"]
    targets = select_targets(world, spec.get("target", {}), rng)
    summary = {"type": kind, "targets": len(targets)}
    if kind == "shift_opinion":
        for i in targets:
            agent = world.agents[i]
            if "delta" in spec:
                new = clip(agent.opinion + spec["delta"])
            else:
                new = clip(agent.opinion + spec.get("amount", 0.5) * (spec["toward"] - agent.opinion))
            agent.stats["opinion_change"] += abs(new - agent.opinion)
            agent.opinion = new
    elif kind == "set_activity":
        for i in targets:
            traits = world.agents[i].traits
            new = spec["value"] if "value" in spec else traits["activity"] * spec["multiplier"]
            traits["activity"] = clip(new, 0.0, 1.0)
    elif kind == "inject_post":
        post = Post(id=len(world.posts), tick=tick, author=CAMPAIGN_AUTHOR, stance=clip(spec["stance"]),
                    text=spec.get("text", "Campaign message"), generated_by="intervention",
                    influence=clip(spec.get("influence", 1.0), 0.0, 1.0), tie=spec.get("tie", 0.5))
        world.posts.append(post)
        for i in targets:
            world.deliver(post, i, 0, spec.get("boost", 1.0))
        summary["post_id"] = post.id
    elif kind in ("add_edges", "remove_edges"):
        if "edges" in spec:
            edges = [(world.index[a], world.index[b]) for a, b in spec["edges"]]
        else:
            followee = world.index[spec["followee"]]
            edges = [(i, followee) for i in targets]
        change = world.network.add_edge if kind == "add_edges" else world.network.remove_edge
        summary["edges_changed"] = sum(change(a, b) for a, b in edges)
    else:
        world.boosts.append({
            "agents": targets, "until": tick + spec.get("duration", 24),
            "boost": spec.get("boost", 1.0), "stance": spec["stance"],
            "tolerance": spec.get("tolerance", 0.5), "extra_slots": spec.get("extra_slots", 0),
        })
    return summary
