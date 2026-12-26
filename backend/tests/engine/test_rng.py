import json
from pathlib import Path

import pytest

from app.engine import PCG32

from .gen_vectors import FIXTURE, vectors

FROZEN = json.loads(Path(FIXTURE).read_text())["vectors"]


def test_reference_implementation_vector():
    # Output of the pcg-c-basic demo for pcg32_srandom(42, 54).
    rng = PCG32(42, 54)
    assert [rng.next_u32() for _ in range(6)] == [
        0xA15C02B7, 0x7B47F409, 0xBA1D3330, 0x83D2F293, 0xBFA4784B, 0xCBED606E]


@pytest.mark.parametrize("frozen", FROZEN, ids=lambda v: f"seed{v['seed']}")
def test_frozen_vectors(frozen):
    current = vectors(frozen["seed"])
    for key, value in frozen.items():
        if key == "gauss" or key.startswith("beta"):  # libm may differ by an ulp
            assert current[key] == pytest.approx(value, rel=1e-12)
        else:
            assert current[key] == value, key


def test_state_round_trip_keeps_gauss_spare():
    rng = PCG32(9)
    rng.gauss()
    clone = PCG32.from_state(json.loads(json.dumps(rng.get_state())))
    assert [clone.gauss() for _ in range(5)] == [rng.gauss() for _ in range(5)]


def test_fork_ignores_parent_consumption():
    a, b = PCG32(1), PCG32(1)
    b.next_u32()
    assert a.fork("x").next_u32() == b.fork("x").next_u32()
    assert a.fork("x").next_u32() != a.fork("y").next_u32()


def test_ranges_and_statistics():
    rng = PCG32(123)
    values = [rng.random() for _ in range(20000)]
    assert 0 <= min(values) and max(values) < 1
    assert sum(values) / len(values) == pytest.approx(0.5, abs=0.01)
    assert {rng.randint(2, 4) for _ in range(200)} == {2, 3, 4}
    gauss = [rng.gauss(1.0, 2.0) for _ in range(20000)]
    assert sum(gauss) / len(gauss) == pytest.approx(1.0, abs=0.05)
    betas = [rng.beta(2, 5) for _ in range(5000)]
    assert sum(betas) / len(betas) == pytest.approx(2 / 7, abs=0.01)
    with pytest.raises(ValueError):
        rng.bounded(0)
