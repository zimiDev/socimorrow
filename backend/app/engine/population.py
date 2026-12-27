"""PopulationEngine: build agents and their network from a PopulationSpec and a seed."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

from .events import canonical_json
from .network import Network, build_network
from .rng import PCG32
from .world import TRAITS, Agent, WorldState

DEFAULT_DISTRIBUTIONS = {
    "openness": {"type": "normal", "mean": 0.5, "std": 0.15},
    "conformity": {"type": "normal", "mean": 0.5, "std": 0.15},
    "activity": {"type": "beta", "a": 2.0, "b": 4.0},
    "influence": {"type": "beta", "a": 2.0, "b": 5.0},
    "stubbornness": {"type": "normal", "mean": 0.3, "std": 0.15},
    "opinion": {"type": "normal", "mean": 0.0, "std": 0.4},
    "confidence": {"type": "normal", "mean": 0.5, "std": 0.15},
}


def sample(dist: dict, rng: PCG32, low: float, high: float) -> float:
    """Draw from a distribution spec, clipped to [low, high]."""
    kind = dist.get("type")
    if kind == "normal":
        value = rng.gauss(dist.get("mean", (low + high) / 2), dist.get("std", (high - low) / 6))
    elif kind == "uniform":
        value = rng.uniform(dist.get("low", low), dist.get("high", high))
    elif kind == "beta":
        a, b = dist.get("low", low), dist.get("high", high)
        value = a + (b - a) * rng.beta(dist.get("a", 2.0), dist.get("b", 2.0))
    elif kind == "fixed":
        value = dist["value"]
    else:
        raise ValueError(f"unknown distribution type: {kind!r}")
    return float(min(high, max(low, value)))


@dataclass
class PopulationSpec:
    size: int
    groups: list[dict] = field(default_factory=list)
    demographics: dict = field(default_factory=dict)
    network: dict = field(default_factory=lambda: {"type": "small_world"})

    def __post_init__(self) -> None:
        if not isinstance(self.size, int) or isinstance(self.size, bool) or self.size < 1:
            raise ValueError("population size must be a positive integer")
        groups = self.groups or [{"name": "population", "share": 1.0}]
        for group in groups:
            unknown = set(group) - {"name", "share", "traits", "opinion", "confidence", "demographics", "policy"}
            if unknown or "name" not in group:
                raise ValueError(f"invalid group definition: {sorted(unknown) or 'missing name'}")
            if set(group.get("traits", {})) - set(TRAITS):
                raise ValueError(f"unknown traits in group {group['name']}")
            share = group.get("share", 1.0)
            if not math.isfinite(share) or share < 0:
                raise ValueError("group shares must be non-negative numbers")
        if len({g["name"] for g in groups}) != len(groups):
            raise ValueError("group names must be unique")
        if sum(g.get("share", 1.0) for g in groups) <= 0:
            raise ValueError("group shares must sum to a positive number")
        self.groups = groups

    def group_counts(self) -> list[int]:
        """Largest-remainder apportionment of ``size`` across groups."""
        total = sum(g.get("share", 1.0) for g in self.groups)
        quotas = [self.size * g.get("share", 1.0) / total for g in self.groups]
        counts = [int(q) for q in quotas]
        order = sorted(range(len(quotas)), key=lambda i: (-(quotas[i] - counts[i]), i))
        for i in order[: self.size - sum(counts)]:
            counts[i] += 1
        return counts

    def to_dict(self) -> dict:
        return {"size": self.size, "groups": self.groups, "demographics": self.demographics,
                "network": self.network}

    @classmethod
    def from_dict(cls, data: dict) -> "PopulationSpec":
        return cls(**data)


@dataclass
class Population:
    spec: PopulationSpec
    seed: int
    agents: list[Agent]
    network: Network

    def snapshot(self) -> dict:
        return {"seed": self.seed, "spec": self.spec.to_dict(),
                "agents": [a.to_dict() for a in self.agents], "network": self.network.to_dict()}

    @property
    def hash(self) -> str:
        data = {"agents": [a.to_dict() for a in self.agents], "network": self.network.to_dict()}
        return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()

    def new_world(self) -> WorldState:
        """A fresh, independent copy of the population as a mutable world."""
        return WorldState(agents=[Agent.from_dict(a.to_dict()) for a in self.agents],
                          network=Network.from_dict(self.network.to_dict()))


class PopulationEngine:
    def build(self, spec: PopulationSpec | dict, seed: int) -> Population:
        if isinstance(spec, dict):
            spec = PopulationSpec.from_dict(spec)
        root = PCG32(seed).fork("population")
        rng = root.fork("agents")
        agents: list[Agent] = []
        blocks: list[int] = []
        width = max(4, len(str(spec.size)))
        for g, (group, count) in enumerate(zip(spec.groups, spec.group_counts())):
            traits_spec = group.get("traits", {})
            demographics = {**spec.demographics, **group.get("demographics", {})}
            for _ in range(count):
                number = len(agents) + 1
                traits = {t: sample(traits_spec.get(t, DEFAULT_DISTRIBUTIONS[t]), rng, 0.0, 1.0)
                          for t in TRAITS}
                opinion = sample(group.get("opinion", DEFAULT_DISTRIBUTIONS["opinion"]), rng, -1.0, 1.0)
                confidence = sample(group.get("confidence", DEFAULT_DISTRIBUTIONS["confidence"]), rng, 0.0, 1.0)
                demo = {}
                for key in sorted(demographics):
                    values = demographics[key]
                    names = sorted(values)
                    demo[key] = names[rng.weighted_index([values[v] for v in names])]
                agent_id = f"a{number:0{width}d}"
                agents.append(Agent(id=agent_id, name=f"Agent {number}", group=group["name"],
                                    demographics=demo, traits=traits, opinion=opinion,
                                    confidence=confidence, policy=group.get("policy", "rule"),
                                    memory_key=agent_id))
                blocks.append(g)
        network = build_network(spec.network, blocks, root.fork("network"))
        return Population(spec, seed, agents, network)
