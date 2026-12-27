"""World state: agents, follow network, posts, inboxes and exposures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .network import Network

TRAITS = ("openness", "conformity", "activity", "influence", "stubbornness")
STAT_KEYS = ("activations", "posts", "replies", "endorsements", "seen", "opinion_change")
CAMPAIGN_AUTHOR = -1


@dataclass
class Agent:
    id: str
    name: str
    group: str
    demographics: dict
    traits: dict
    opinion: float
    confidence: float
    policy: str = "rule"
    memory_key: str = ""
    stats: dict = field(default_factory=lambda: dict.fromkeys(STAT_KEYS, 0))

    def to_dict(self) -> dict:
        return {**self.__dict__, "demographics": dict(self.demographics),
                "traits": dict(self.traits), "stats": dict(self.stats)}

    @classmethod
    def from_dict(cls, data: dict) -> "Agent":
        return cls(**{**data, "demographics": dict(data["demographics"]),
                      "traits": dict(data["traits"]), "stats": dict(data["stats"])})


@dataclass
class Post:
    id: int
    tick: int
    author: int  # agent index, or CAMPAIGN_AUTHOR for injected posts
    stance: float
    text: str
    parent: int | None = None
    reach: int = 0
    endorsements: int = 0
    depth: int = 0  # longest endorsement chain that delivered this post
    generated_by: str = "template"
    influence: float = 0.0  # author influence at creation time
    tie: float | None = None  # fixed tie strength for injected posts

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class WorldState:
    agents: list[Agent]
    network: Network
    posts: list[Post] = field(default_factory=list)
    inbox: list[dict] = field(default_factory=list)  # per agent: {post_id: [hop, score_boost]}
    exposures: list[dict] = field(default_factory=list)  # per agent: {post_id: hop}
    boosts: list[dict] = field(default_factory=list)  # active exposure_boost interventions
    counters: dict = field(default_factory=lambda: {"posts": 0, "replies": 0, "endorsements": 0,
                                                    "deliveries": 0, "activations": 0})

    def __post_init__(self) -> None:
        if not self.inbox:
            self.inbox = [{} for _ in self.agents]
        if not self.exposures:
            self.exposures = [{} for _ in self.agents]
        self.index = {agent.id: i for i, agent in enumerate(self.agents)}

    def deliver(self, post: Post, agent: int, hop: int, boost: float = 0.0) -> bool:
        if agent == post.author or post.id in self.exposures[agent] or post.id in self.inbox[agent]:
            return False
        self.inbox[agent][post.id] = [hop, boost]
        post.reach += 1
        post.depth = max(post.depth, hop)
        self.counters["deliveries"] += 1
        return True

    def to_dict(self) -> dict:
        return {
            "agents": [a.to_dict() for a in self.agents],
            "network": self.network.to_dict(),
            "posts": [p.to_dict() for p in self.posts],
            "inbox": [sorted([pid, v[0], v[1]] for pid, v in box.items()) for box in self.inbox],
            "exposures": [sorted([pid, hop] for pid, hop in seen.items()) for seen in self.exposures],
            "boosts": [dict(b) for b in self.boosts],
            "counters": dict(self.counters),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorldState":
        return cls(
            agents=[Agent.from_dict(a) for a in data["agents"]],
            network=Network.from_dict(data["network"]),
            posts=[Post(**p) for p in data["posts"]],
            inbox=[{pid: [hop, boost] for pid, hop, boost in box} for box in data["inbox"]],
            exposures=[{pid: hop for pid, hop in seen} for seen in data["exposures"]],
            boosts=[dict(b) for b in data["boosts"]],
            counters=dict(data["counters"]),
        )
