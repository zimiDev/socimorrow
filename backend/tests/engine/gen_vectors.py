"""Regenerate the frozen RNG fixture (only when the algorithm deliberately changes):

    cd backend && uv run python tests/engine/gen_vectors.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.engine.rng import PCG32  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "pcg32_vectors.json"


def vectors(seed: int) -> dict:
    def draw(method, count=10):
        rng = PCG32(seed)
        return [method(rng) for _ in range(count)]

    shuffled = list(range(20))
    PCG32(seed).shuffle(shuffled)
    fork_int = PCG32(seed).fork(7)
    fork_str = PCG32(seed).fork("decide")
    return {
        "seed": seed,
        "seq": 54,
        "next_u32": draw(lambda r: r.next_u32(), 20),
        "random": draw(lambda r: r.random()),
        "bounded_1000": draw(lambda r: r.bounded(1000)),
        "shuffle_range20": shuffled,
        "gauss": draw(lambda r: r.gauss()),
        "beta_2_5": draw(lambda r: r.beta(2.0, 5.0), 5),
        "beta_0.5_0.5": draw(lambda r: r.beta(0.5, 0.5), 5),
        "fork_7_next_u32": [fork_int.next_u32() for _ in range(5)],
        "fork_decide_next_u32": [fork_str.next_u32() for _ in range(5)],
    }


if __name__ == "__main__":
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps({"algorithm": "PCG32 XSH-RR 64/32",
                                   "vectors": [vectors(s) for s in (0, 1, 42)]}, indent=1) + "\n")
