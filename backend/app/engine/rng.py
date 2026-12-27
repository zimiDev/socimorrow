"""PCG32 (XSH-RR 64/32) seeded random numbers.

The algorithms here are part of the engine's reproducibility contract: a port
(e.g. ``frontend/public/demo/engine.mjs``) must follow them step by step. See
``docs/engine/models.md`` section "Random numbers".
"""

from __future__ import annotations

import math
from typing import Any, MutableSequence, Sequence

MASK32 = 0xFFFFFFFF
MASK64 = 0xFFFFFFFFFFFFFFFF
MULTIPLIER = 6364136223846793005
DEFAULT_SEQ = 54
TWO32 = 4294967296.0


def splitmix64(value: int) -> int:
    z = (value + 0x9E3779B97F4A7C15) & MASK64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return z ^ (z >> 31)


def fnv1a64(text: str) -> int:
    h = 0xCBF29CE484222325
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 0x100000001B3) & MASK64
    return h


class PCG32:
    """PCG32 generator seeded exactly like the reference ``pcg32_srandom_r``."""

    __slots__ = ("seed", "seq", "state", "inc", "spare")

    def __init__(self, seed: int, seq: int = DEFAULT_SEQ):
        self.seed = seed & MASK64
        self.seq = seq & MASK64
        self.state = 0
        self.inc = ((self.seq << 1) | 1) & MASK64
        self.spare: float | None = None
        self.next_u32()
        self.state = (self.state + self.seed) & MASK64
        self.next_u32()

    def next_u32(self) -> int:
        old = self.state
        self.state = (old * MULTIPLIER + self.inc) & MASK64
        xorshifted = (((old >> 18) ^ old) >> 27) & MASK32
        rot = old >> 59
        return ((xorshifted >> rot) | (xorshifted << ((32 - rot) & 31))) & MASK32

    def random(self) -> float:
        """Uniform float in [0, 1) built from 32 bits."""
        return self.next_u32() / TWO32

    def uniform(self, low: float, high: float) -> float:
        return low + (high - low) * self.random()

    def bounded(self, n: int) -> int:
        """Unbiased integer in [0, n) by rejection (reference ``pcg32_boundedrand_r``)."""
        if not 0 < n <= MASK32:
            raise ValueError("bound must be in [1, 2**32 - 1]")
        threshold = (0x100000000 - n) % n
        while True:
            value = self.next_u32()
            if value >= threshold:
                return value % n

    def randint(self, low: int, high: int) -> int:
        """Integer in [low, high], both inclusive."""
        return low + self.bounded(high - low + 1)

    def choice(self, items: Sequence[Any]) -> Any:
        return items[self.bounded(len(items))]

    def weighted_index(self, weights: Sequence[float]) -> int:
        total = sum(weights)
        if total <= 0:
            raise ValueError("weights must have a positive sum")
        point = self.random() * total
        acc = 0.0
        for index, weight in enumerate(weights):
            acc += weight
            if point < acc:
                return index
        return max(i for i, w in enumerate(weights) if w > 0)

    def shuffle(self, items: MutableSequence[Any]) -> None:
        """Fisher-Yates from the last index down, using :meth:`bounded`."""
        for i in range(len(items) - 1, 0, -1):
            j = self.bounded(i + 1)
            items[i], items[j] = items[j], items[i]

    def gauss(self, mean: float = 0.0, std: float = 1.0) -> float:
        """Box-Muller (trigonometric form); the second value is cached."""
        if self.spare is not None:
            z, self.spare = self.spare, None
        else:
            u1 = 1.0 - self.random()  # (0, 1], so log() is finite
            u2 = self.random()
            radius = math.sqrt(-2.0 * math.log(u1))
            z = radius * math.cos(2.0 * math.pi * u2)
            self.spare = radius * math.sin(2.0 * math.pi * u2)
        return mean + std * z

    def gamma(self, shape: float) -> float:
        """Marsaglia-Tsang gamma(shape, 1)."""
        if shape <= 0:
            raise ValueError("gamma shape must be positive")
        if shape < 1:
            u = 1.0 - self.random()
            return self.gamma(shape + 1.0) * u ** (1.0 / shape)
        d = shape - 1.0 / 3.0
        c = 1.0 / math.sqrt(9.0 * d)
        while True:
            x = self.gauss()
            v = 1.0 + c * x
            if v <= 0:
                continue
            v = v * v * v
            u = 1.0 - self.random()
            if math.log(u) < 0.5 * x * x + d - d * v + d * math.log(v):
                return d * v

    def beta(self, a: float, b: float) -> float:
        x = self.gamma(a)
        y = self.gamma(b)
        return x / (x + y) if x + y > 0 else 0.5

    def fork(self, stream_id: int | str) -> "PCG32":
        """Independent substream. Depends only on (seed, seq, stream_id), never on
        how many numbers the parent has already produced."""
        sid = fnv1a64(stream_id) if isinstance(stream_id, str) else stream_id & MASK64
        child_seed = splitmix64(self.seed ^ splitmix64(sid))
        child_seq = splitmix64(child_seed ^ splitmix64(self.seq))
        return PCG32(child_seed, child_seq)

    def get_state(self) -> dict:
        return {
            "seed": str(self.seed),
            "seq": str(self.seq),
            "state": str(self.state),
            "inc": str(self.inc),
            "spare": self.spare,
        }

    @classmethod
    def from_state(cls, data: dict) -> "PCG32":
        rng = cls(int(data["seed"]), int(data["seq"]))
        rng.state = int(data["state"])
        rng.inc = int(data["inc"])
        rng.spare = data["spare"]
        return rng
