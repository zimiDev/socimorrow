"""Directed follow graphs. ``following[i]`` holds the agents that ``i`` follows."""

from __future__ import annotations

import math
from bisect import bisect_left
from typing import Iterator, Sequence

from .rng import PCG32


class Network:
    def __init__(self, n: int) -> None:
        self.n = n
        # Sorted lists so iteration order never depends on insertion history.
        self.following: list[list[int]] = [[] for _ in range(n)]
        self.followers: list[list[int]] = [[] for _ in range(n)]

    def follows(self, a: int, b: int) -> bool:
        row = self.following[a]
        i = bisect_left(row, b)
        return i < len(row) and row[i] == b

    def add_edge(self, follower: int, followee: int) -> bool:
        if follower == followee or self.follows(follower, followee):
            return False
        for row, value in ((self.following[follower], followee), (self.followers[followee], follower)):
            row.insert(bisect_left(row, value), value)
        return True

    def remove_edge(self, follower: int, followee: int) -> bool:
        if not self.follows(follower, followee):
            return False
        self.following[follower].remove(followee)
        self.followers[followee].remove(follower)
        return True

    def edges(self) -> Iterator[tuple[int, int]]:
        for a, row in enumerate(self.following):
            for b in row:
                yield a, b

    @property
    def edge_count(self) -> int:
        return sum(len(row) for row in self.following)

    def to_dict(self) -> dict:
        return {"n": self.n, "following": [list(row) for row in self.following]}

    @classmethod
    def from_dict(cls, data: dict) -> "Network":
        net = cls(data["n"])
        for a, row in enumerate(data["following"]):
            net.following[a] = list(row)
            for b in row:
                net.followers[b].append(a)  # a ascends, so each list stays sorted
        return net


def _skip_sample(total: int, p: float, rng: PCG32) -> Iterator[int]:
    """Indices in range(total), each kept with probability p (geometric skipping)."""
    if p <= 0 or total <= 0:
        return
    if p >= 1:
        yield from range(total)
        return
    log_q = math.log1p(-p)
    i = -1
    while True:
        skip = math.log(1.0 - rng.random()) / log_q
        if skip >= total:  # also infinite for a denormal p
            return
        i += 1 + int(skip)
        if i >= total:
            return
        yield i


def erdos_renyi(n: int, p: float, rng: PCG32) -> Network:
    """Each ordered pair (i, j), i != j, is an edge with probability p."""
    net = Network(n)
    for index in _skip_sample(n * (n - 1), p, rng):
        i, j = divmod(index, n - 1)
        net.add_edge(i, j if j < i else j + 1)
    return net


def watts_strogatz(n: int, k: int, beta: float, rng: PCG32) -> Network:
    """Ring where each node follows k/2 neighbours per side; each edge is rewired with prob. beta."""
    net = Network(n)
    half = min(max(k // 2, 0), (n - 1) // 2)
    for i in range(n):
        for d in range(1, half + 1):
            net.add_edge(i, (i + d) % n)
            net.add_edge(i, (i - d) % n)
    for i in range(n):
        for d in range(1, half + 1):
            for target in ((i + d) % n, (i - d) % n):
                if rng.random() < beta and net.follows(i, target) and len(net.following[i]) < n - 1:
                    new = rng.bounded(n)
                    while new == i or net.follows(i, new):
                        new = rng.bounded(n)
                    net.remove_edge(i, target)
                    net.add_edge(i, new)
    return net


def barabasi_albert(n: int, m: int, rng: PCG32, reciprocity: float = 0.3) -> Network:
    """Preferential attachment: each new node follows m existing nodes chosen by degree;
    each of them follows back with probability ``reciprocity``."""
    net = Network(n)
    if n < 2:
        return net
    m = max(1, min(m, n - 1))
    degree_urn: list[int] = []

    def link(a: int, b: int) -> None:
        if net.add_edge(a, b):
            degree_urn.extend((a, b))

    seed_size = m + 1
    for i in range(seed_size):
        for j in range(seed_size):
            link(i, j)
    for node in range(seed_size, n):
        targets: list[int] = []
        while len(targets) < m:
            candidate = rng.choice(degree_urn)
            if candidate not in targets:
                targets.append(candidate)
        for target in targets:
            link(node, target)
            if rng.random() < reciprocity:
                link(target, node)
    return net


def stochastic_block(blocks: Sequence[int], p_in: float, p_out: float, rng: PCG32) -> Network:
    """``blocks[i]`` is the block label of node i."""
    n = len(blocks)
    net = Network(n)
    members: dict[int, list[int]] = {}
    for i, label in enumerate(blocks):
        members.setdefault(label, []).append(i)
    labels = sorted(members)
    for a in labels:
        for b in labels:
            rows, cols = members[a], members[b]
            p = p_in if a == b else p_out
            for index in _skip_sample(len(rows) * len(cols), p, rng):
                i, j = divmod(index, len(cols))
                net.add_edge(rows[i], cols[j])
    return net


NETWORK_PARAMS = {
    "random": {"p", "avg_degree"},
    "small_world": {"k", "beta"},
    "scale_free": {"m", "reciprocity"},
    "groups": {"p_in", "p_out"},
}


def build_network(spec: dict | None, blocks: Sequence[int], rng: PCG32) -> Network:
    spec = dict(spec or {"type": "small_world"})
    kind = spec.pop("type", "small_world")
    if kind not in NETWORK_PARAMS:
        raise ValueError(f"unknown network type: {kind}")
    unknown = set(spec) - NETWORK_PARAMS[kind]
    if unknown:
        raise ValueError(f"unknown network parameters for {kind}: {sorted(unknown)}")
    n = len(blocks)
    if kind == "random":
        p = spec.get("p", min(1.0, spec.get("avg_degree", 8) / max(n - 1, 1)))
        return erdos_renyi(n, p, rng)
    if kind == "small_world":
        return watts_strogatz(n, spec.get("k", 8), spec.get("beta", 0.1), rng)
    if kind == "scale_free":
        return barabasi_albert(n, spec.get("m", 4), rng, spec.get("reciprocity", 0.3))
    return stochastic_block(blocks, spec.get("p_in", min(1.0, 8 / max(n, 1))),
                            spec.get("p_out", min(1.0, 1 / max(n, 1))), rng)
