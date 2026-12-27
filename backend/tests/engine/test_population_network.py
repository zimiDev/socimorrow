import numpy as np
import pytest

from app.engine import PCG32, PopulationSpec, barabasi_albert, erdos_renyi, stochastic_block, watts_strogatz

from .helpers import population


def connected(net):
    seen, stack = {0}, [0]
    while stack:
        node = stack.pop()
        for other in net.following[node] + net.followers[node]:
            if other not in seen:
                seen.add(other)
                stack.append(other)
    return len(seen) == net.n


def test_same_seed_same_population():
    assert population(seed=1).hash == population(seed=1).hash
    assert population(seed=1).hash != population(seed=2).hash


def test_distributions_groups_and_demographics():
    pop = population(size=4000, groups=[
        {"name": "a", "share": 0.75, "opinion": {"type": "normal", "mean": 0.3, "std": 0.2},
         "traits": {"activity": {"type": "uniform", "low": 0.2, "high": 0.4},
                    "openness": {"type": "fixed", "value": 0.9}},
         "demographics": {"age_band": {"young": 0.8, "old": 0.2}}},
        {"name": "b", "share": 0.25, "opinion": {"type": "beta", "a": 5, "b": 2, "low": -1, "high": 1}},
    ])
    a = [x for x in pop.agents if x.group == "a"]
    b = [x for x in pop.agents if x.group == "b"]
    assert (len(a), len(b)) == (3000, 1000)
    assert np.mean([x.opinion for x in a]) == pytest.approx(0.3, abs=0.02)
    assert np.std([x.opinion for x in a]) == pytest.approx(0.2, abs=0.02)
    assert np.mean([x.opinion for x in b]) == pytest.approx(-1 + 2 * 5 / 7, abs=0.03)
    assert all(0.2 <= x.traits["activity"] <= 0.4 and x.traits["openness"] == 0.9 for x in a)
    assert np.mean([x.demographics["age_band"] == "young" for x in a]) == pytest.approx(0.8, abs=0.03)
    assert all(-1 <= x.opinion <= 1 for x in pop.agents)


@pytest.mark.parametrize("spec", [
    {"size": 0}, {"size": 2.5}, {"size": 5, "groups": [{"name": "a", "share": -1}]},
    {"size": 5, "groups": [{"name": "a", "traits": {"wit": {}}}]},
    {"size": 5, "groups": [{"name": "a"}, {"name": "a"}]},
])
def test_invalid_spec(spec):
    with pytest.raises(ValueError):
        PopulationSpec(**spec)


def test_network_properties():
    ws = watts_strogatz(200, 8, 0.1, PCG32(1))
    assert ws.edge_count == 200 * 8 and all(len(r) == 8 for r in ws.following) and connected(ws)
    ring = watts_strogatz(10, 4, 0.0, PCG32(1))
    assert ring.following[0] == [1, 2, 8, 9]

    er = erdos_renyi(500, 0.02, PCG32(2))
    assert er.edge_count / 500 == pytest.approx(0.02 * 499, rel=0.1)
    assert erdos_renyi(20, 1.0, PCG32(2)).edge_count == 20 * 19
    assert erdos_renyi(20, 0.0, PCG32(2)).edge_count == 0

    ba = barabasi_albert(500, 3, PCG32(3))
    assert min(len(r) for r in ba.following) >= 3 and connected(ba)
    indegree = sorted((len(r) for r in ba.followers), reverse=True)
    assert indegree[0] > 5 * np.median(indegree)

    blocks = [0] * 100 + [1] * 100
    sbm = stochastic_block(blocks, 0.2, 0.005, PCG32(4))
    within = sum(blocks[a] == blocks[b] for a, b in sbm.edges())
    assert within / sbm.edge_count > 0.9
    for net in (ws, er, ba, sbm):
        assert all(i not in row and row == sorted(set(row)) for i, row in enumerate(net.following))
        assert sum(map(len, net.followers)) == net.edge_count


@pytest.mark.parametrize("kind", ["random", "small_world", "scale_free", "groups"])
def test_every_network_type_builds(kind):
    assert population(size=50, network={"type": kind}).network.edge_count > 0


def test_unknown_network_rejected():
    with pytest.raises(ValueError):
        population(network={"type": "torus"})
    with pytest.raises(ValueError):
        population(network={"type": "random", "beta": 1})
