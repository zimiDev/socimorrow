import math

import numpy as np
import pytest

from app.engine import (PCG32, FeedItem, InMemoryMemory, InteractionEngine, SQLiteMemory,
                        bimodality_coefficient, kmeans, make_config, opinion_metrics)

from .helpers import engine, manual_population


def interaction(**influence):
    config = make_config({"influence": influence})
    return InteractionEngine(config["feed"], config["influence"])


def item(stance, influence=1.0, tie=1.0):
    return FeedItem(0, "a0002", stance, "", 0, tie, influence, 1.0)


def test_influence_within_epsilon_converges():
    # openness 0.5 -> epsilon 0.5; mu 0.15, weight 1
    model = interaction()
    assert model.update_opinion(0.0, 0.5, 0.0, [item(0.4)]) == pytest.approx(0.06)
    assert model.update_opinion(0.0, 0.5, 0.5, [item(0.4)]) == pytest.approx(0.03)
    assert model.update_opinion(0.0, 0.5, 0.0, [item(0.4, influence=0.0, tie=0.5)]) == pytest.approx(0.015)


def test_influence_outside_epsilon_no_change_unless_repulsion():
    assert interaction().update_opinion(-0.8, 0.5, 0.0, [item(0.8)]) == -0.8
    repelled = interaction(repulsion=True).update_opinion(-0.8, 0.5, 0.0, [item(0.8)])
    assert repelled == pytest.approx(-0.8 - 0.05 * 1.6)
    assert interaction(repulsion=True).update_opinion(-0.99, 0.5, 0.0, [item(0.8)]) == -1.0
    # gap between epsilon and the rejection threshold: nothing happens
    assert interaction(repulsion=True).update_opinion(-0.4, 0.5, 0.0, [item(0.4)]) == -0.4


def test_config_validation():
    assert make_config({"influence.mu": 0.3})["influence"]["mu"] == 0.3
    for bad in ({"nope": 1}, {"influence.nope": 1}, {"feed": 3}, {"ticks": "5"}, {"ticks": 0}):
        with pytest.raises(ValueError):
            make_config(bad)


def test_diffusion_through_endorsement():
    pop = manual_population([0.5, 0.5, 0.5], edges=[(1, 0), (2, 1)])
    world = pop.new_world()
    from app.engine import Post
    post = Post(id=0, tick=0, author=0, stance=0.5, text="x")
    world.posts.append(post)
    InteractionEngine.publish(world, post)
    assert 0 in world.inbox[1] and 0 not in world.inbox[2]
    world.exposures[1][0] = world.inbox[1].pop(0)[0]
    InteractionEngine.endorse(world, 1, post)
    assert world.inbox[2][0] == [1, 0.0]
    assert (post.reach, post.depth, post.endorsements) == (2, 1, 1)


def test_opinion_metrics_hand_computed():
    m = opinion_metrics([-1.0, -0.5, 0.0, 0.05, 1.0])
    assert m["mean_opinion"] == pytest.approx(-0.09)
    assert m["median_opinion"] == 0.0
    assert m["opinion_histogram"] == [1, 0, 1, 0, 0, 2, 0, 0, 0, 1]
    assert (m["share_support"], m["share_oppose"], m["share_neutral"]) == (0.2, 0.4, 0.4)
    assert m["consensus"] == 0.4
    assert m["variance"] == pytest.approx(np.var([-1.0, -0.5, 0.0, 0.05, 1.0]))


def test_bimodality_coefficient():
    # +-1 split, n=4: g1=0, g2=-2; G2 = (5*-2+6)*3/(2*1) = -6; BC = 1/(-6+13.5)
    assert bimodality_coefficient(np.array([-1.0, -1.0, 1.0, 1.0])) == pytest.approx(1 / 7.5)
    two_camps = np.array([-0.9] * 100 + [0.9] * 100)
    bell = np.array([PCG32(1).fork(i).gauss() for i in range(500)])
    assert bimodality_coefficient(two_camps) > 0.555 > bimodality_coefficient(bell)
    assert bimodality_coefficient(np.zeros(10)) is None
    assert bimodality_coefficient(np.array([1.0, 2.0])) is None


def test_kmeans_separates_blobs():
    data = np.array([[0, 0], [0.1, 0], [5, 5], [5.1, 5]])
    labels, _ = kmeans(data, 2, PCG32(1))
    assert labels[0] == labels[1] != labels[2] == labels[3]
    assert len(kmeans(np.zeros((4, 2)), 3, PCG32(1))[1]) == 1


def test_run_metrics_and_consensus_time():
    result = engine(manual_population([0.3, 0.3, 0.3], edges=[(0, 1), (1, 2), (2, 0)]), ticks=3).run_sync()
    assert [row["tick"] for row in result.series] == [0, 1, 2]
    assert result.summary["time_to_consensus"] == 0
    assert result.summary["final"]["mean_opinion"] == pytest.approx(0.3, abs=0.05)
    assert result.summary["totals"]["posts"] == sum(r["posts"] for r in result.series)
    assert sum(c["size"] for c in result.summary["behaviour_clusters"]) == 3
    assert all(not isinstance(v, float) or math.isfinite(v) for v in result.summary["final"].values())


@pytest.fixture(params=["memory", "sqlite", "sqlite-file"])
def memory(request, tmp_path):
    if request.param == "memory":
        backend = InMemoryMemory()
    else:
        backend = SQLiteMemory(":memory:" if request.param == "sqlite" else str(tmp_path / "m.db"))
    yield backend
    backend.close()


def test_memory_backends_behave_alike(memory):
    memory.add("a", 1, "seen", "tax policy is good")
    memory.add("a", 2, "post", "the weather is nice")
    memory.add("a", 3, "seen", "tax tax policy")
    memory.add("b", 1, "seen", "tax")
    assert [m["tick"] for m in memory.recent("a", 2)] == [2, 3]
    assert [m["tick"] for m in memory.search("a", "tax policy", 5)] == [3, 1]
    assert memory.search("a", "zebra") == [] and memory.search("a", "") == []
    assert (memory.count(), memory.count("a")) == (4, 3)
    rows = memory.export()
    memory.clear()
    memory.load(rows)
    assert memory.export() == rows


def test_simulation_records_same_memories_in_both_backends():
    exports = []
    for backend in (InMemoryMemory(), SQLiteMemory()):
        engine(memory=backend).run_sync()
        exports.append(backend.export())
    assert exports[0] == exports[1] and exports[0]
