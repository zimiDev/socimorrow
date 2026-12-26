"""InteractionEngine: feed selection, bounded-confidence influence and diffusion."""

from __future__ import annotations

import heapq
from bisect import bisect_left

from .behavior import FeedItem
from .world import CAMPAIGN_AUTHOR, Post, WorldState

INDIRECT_TIE = 0.5


def _contains(sorted_ids: list[int], value: int) -> bool:
    i = bisect_left(sorted_ids, value)
    return i < len(sorted_ids) and sorted_ids[i] == value


class InteractionEngine:
    def __init__(self, feed: dict, influence: dict) -> None:
        self.feed = feed
        self.influence = influence
        self._decay: list[float] = []

    def epsilon(self, openness: float) -> float:
        low, high = self.influence["eps_min"], self.influence["eps_max"]
        return low + (high - low) * openness

    def _recency(self, age: int) -> float:
        while len(self._decay) <= age:
            self._decay.append(0.5 ** (len(self._decay) / self.feed["half_life"]))
        return self._decay[age]

    def build_feed(self, world: WorldState, i: int, tick: int) -> list[FeedItem]:
        """Top ``size`` undelivered-to-attention posts for agent i; prunes expired ones."""
        box = world.inbox[i]
        if not box:
            return []
        agent = world.agents[i]
        opinion = agent.opinion
        window = self.feed["window"]
        w_r, w_a, w_h = self.feed["w_recency"], self.feed["w_influence"], self.feed["w_homophily"]
        boosts = [b for b in world.boosts if b["until"] > tick and _contains(b["agents"], i)]
        size = self.feed["size"] + sum(b["extra_slots"] for b in boosts)
        posts = world.posts
        ranked = []
        expired = []
        for pid, (_, extra) in box.items():
            post = posts[pid]
            age = tick - post.tick
            if age > window:
                expired.append(pid)
                continue
            stance = post.stance
            score = (w_r * self._recency(age) + w_a * post.influence
                     + w_h * (1.0 - abs(opinion - stance) / 2.0) + extra)
            for b in boosts:
                if abs(stance - b["stance"]) <= b["tolerance"]:
                    score += b["boost"]
            ranked.append((-score, pid))
        for pid in expired:
            del box[pid]
        items = []
        for negative, pid in heapq.nsmallest(size, ranked):
            post = posts[pid]
            items.append(FeedItem(
                post_id=pid, author_id=self.author_id(world, post), stance=post.stance,
                text=post.text, hop=box[pid][0], tie=self.tie(world, i, post),
                influence=post.influence, score=-negative))
        return items

    @staticmethod
    def author_id(world: WorldState, post: Post) -> str:
        return "campaign" if post.author == CAMPAIGN_AUTHOR else world.agents[post.author].id

    @staticmethod
    def tie(world: WorldState, i: int, post: Post) -> float:
        if post.tie is not None:
            return post.tie
        return 1.0 if world.network.follows(i, post.author) else INDIRECT_TIE

    def update_opinion(self, opinion: float, openness: float, stubbornness: float,
                       feed: list[FeedItem]) -> float:
        """Sequential bounded-confidence update over the feed, optional repulsion."""
        cfg = self.influence
        epsilon = self.epsilon(openness)
        plasticity = 1.0 - stubbornness
        for item in feed:
            gap = item.stance - opinion
            weight = (0.5 + 0.5 * item.influence) * item.tie
            if abs(gap) < epsilon:
                opinion += cfg["mu"] * plasticity * weight * gap
            elif cfg["repulsion"] and abs(gap) > cfg["rejection_threshold"]:
                opinion -= cfg["mu_repulsion"] * plasticity * weight * gap
            opinion = max(-1.0, min(1.0, opinion))
        return opinion

    @staticmethod
    def publish(world: WorldState, post: Post) -> None:
        """Deliver a new agent post to the author's followers (and the replied-to author)."""
        for follower in world.network.followers[post.author]:
            world.deliver(post, follower, 0)
        if post.parent is not None:
            parent_author = world.posts[post.parent].author
            if parent_author != CAMPAIGN_AUTHOR:
                world.deliver(post, parent_author, 0)

    @staticmethod
    def endorse(world: WorldState, endorser: int, post: Post) -> None:
        """Diffusion: an endorsement shows the post to the endorser's followers."""
        post.endorsements += 1
        hop = world.exposures[endorser].get(post.id, 0) + 1
        for follower in world.network.followers[endorser]:
            world.deliver(post, follower, hop)
