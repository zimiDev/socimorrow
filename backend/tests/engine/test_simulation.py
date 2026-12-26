import asyncio
import json
import threading
import time

import pytest

from app.engine import (CheckpointError, Decision, Limits, RunStatus, SimulationEngine, SQLiteMemory)

from .helpers import engine, manual_population, population

INTERVENTIONS = [
    {"type": "inject_post", "tick": 2, "stance": 0.6, "target": {"fraction": 0.3}},
    {"type": "shift_opinion", "tick": 8, "delta": 0.1, "target": {"fraction": 0.5}},
    {"type": "exposure_boost", "tick": 4, "stance": 0.5, "duration": 10, "extra_slots": 2},
]


def sim(**kwargs):
    return engine(ticks=16, interventions=INTERVENTIONS, **kwargs)


def final(result, eng):
    return result.log_hash, eng.world.to_dict(), result.series, result.summary


def test_determinism_and_seed_sensitivity():
    pop = population()
    before = pop.hash
    first, second = sim(pop=pop), sim(pop=pop)
    a, b = first.run_sync(), second.run_sync()
    assert a.status is RunStatus.COMPLETED and a.ticks_completed == 16
    assert final(a, first) == final(b, second)
    assert [e.to_dict() for e in first.events] == [e.to_dict() for e in second.events]
    assert sim(pop=pop, seed=4).run_sync().log_hash != a.log_hash
    assert pop.hash == before  # runs never mutate the shared population
    assert {"post_created", "post_seen", "opinion_changed", "agent_act"} <= {e.kind for e in first.events}
    assert first.manifest()["deterministic"]


def test_observers_and_jsonl_sink(tmp_path):
    seen = []

    def broken(event):
        raise RuntimeError("observer bug")

    eng = sim(observers=[seen.append, broken], event_sink=tmp_path / "events.jsonl")
    result = eng.run_sync()
    assert result.status is RunStatus.COMPLETED
    lines = (tmp_path / "events.jsonl").read_text().splitlines()
    assert [json.loads(line) for line in lines] == [e.to_dict() for e in seen]


def test_interventions_effects():
    pop = manual_population([0.0, 0.0, 0.0, 0.0], activity=0.0)
    eng = engine(pop, ticks=2, interventions=[
        {"type": "shift_opinion", "tick": 0, "delta": 0.4, "target": {"ids": ["a0001"]}},
        {"type": "shift_opinion", "tick": 0, "toward": -1.0, "amount": 0.5, "target": {"ids": ["a0002"]}},
        {"type": "set_activity", "tick": 0, "value": 0.7, "target": {"fraction": 0.5}},
        {"type": "inject_post", "tick": 1, "stance": 0.9, "target": {"fraction": 0.5}},
        {"type": "add_edges", "tick": 1, "followee": "a0001"},
        {"type": "remove_edges", "tick": 1, "edges": [["a0002", "a0001"]]},
    ])
    eng.run_sync()
    agents = eng.world.agents
    assert sum(a.traits["activity"] == 0.7 for a in agents) == 2
    assert agents[0].opinion == pytest.approx(0.4, abs=0.2)
    assert eng.world.network.following == [[], [], [0], [0]]
    post = eng.world.posts[[p.author for p in eng.world.posts].index(-1)]
    assert post.reach == 2 and post.generated_by == "intervention"
    applied = [e.payload for e in eng.events if e.kind == "intervention_applied"]
    assert [p["type"] for p in applied][:3] == ["shift_opinion", "shift_opinion", "set_activity"]


def test_campaign_moves_opinions():
    pop = population(size=100)
    base = engine(pop, ticks=24).run_sync()
    pushed = engine(pop, ticks=24, interventions=[
        {"type": "inject_post", "tick": t, "stance": 0.4} for t in range(0, 20, 2)]).run_sync()
    assert pushed.summary["final"]["mean_opinion"] > base.summary["final"]["mean_opinion"] + 0.03


@pytest.mark.parametrize("spec", [
    {"type": "nope", "tick": 0}, {"type": "shift_opinion", "tick": 0},
    {"type": "inject_post", "tick": 0}, {"type": "set_activity", "tick": -1, "value": 1},
    {"type": "inject_post", "tick": 0, "stance": 0, "target": {"fraction": 2}},
])
def test_invalid_intervention_rejected(spec):
    with pytest.raises(ValueError):
        engine(interventions=[spec])


@pytest.mark.parametrize("limits, resource", [
    ({"max_agents": 10}, "agents"), ({"max_ticks": 5}, "ticks"),
    ({"max_events": 100}, "events"), ({"max_wall_seconds": 0.0}, "wall_seconds"),
])
def test_governor_limits(limits, resource):
    eng = sim(governor=limits)
    result = eng.run_sync()
    assert result.status is RunStatus.CANCELLED and resource in result.error
    exceeded = [e for e in eng.events if e.kind == "budget_exceeded"]
    assert exceeded[0].payload["resource"] == resource
    assert eng.events[-1].kind == "run_cancelled"
    if resource == "events":
        assert result.event_count == 100


def test_pause_resume_matches_uninterrupted():
    plain = sim()
    expected = plain.run_sync()
    eng = sim()
    eng.observers.append(lambda e: e.kind == "tick_end" and e.tick == 3 and eng.pause())

    async def scenario():
        task = asyncio.create_task(eng.run())
        while eng.status is not RunStatus.PAUSED:
            await asyncio.sleep(0.005)
        assert eng.clock.tick == 4
        await asyncio.sleep(0.03)
        assert eng.clock.tick == 4
        eng.resume()
        return await task

    result = asyncio.run(scenario())
    assert result.status is RunStatus.COMPLETED
    assert result.log_hash == expected.log_hash
    kinds = [e.kind for e in eng.events]
    assert kinds.index("run_paused") < kinds.index("run_resumed")
    with pytest.raises(RuntimeError):
        eng.run_sync()


def test_cancel_from_another_thread_while_paused():
    eng = sim()
    eng.pause()
    results = []
    thread = threading.Thread(target=lambda: results.append(eng.run_sync()))
    thread.start()
    for _ in range(500):
        if eng.status is RunStatus.PAUSED:
            break
        time.sleep(0.005)
    eng.cancel()
    thread.join(timeout=5)
    assert results[0].status is RunStatus.CANCELLED and results[0].ticks_completed == 0


def test_task_cancellation():
    eng = sim()

    async def scenario():
        eng.pause()
        task = asyncio.create_task(eng.run())
        await asyncio.sleep(0.03)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert eng.status is RunStatus.CANCELLED


@pytest.mark.parametrize("use_memory", [False, True])
def test_checkpoint_restore_continue_is_identical(tmp_path, use_memory):
    def backend():
        return SQLiteMemory() if use_memory else None

    plain = sim(memory=backend())
    expected = plain.run_sync()

    path = tmp_path / "run.ckpt.json"
    first = sim(checkpoint_path=path, checkpoint_every=5, memory=backend(),
                event_sink=tmp_path / "events.jsonl")
    first.observers.append(lambda e: e.kind == "tick_end" and e.tick == 6 and first.cancel())
    assert first.run_sync().status is RunStatus.CANCELLED
    assert json.loads(path.read_text())["tick"] == 5

    second = SimulationEngine.resume_from_checkpoint(path, memory=backend(),
                                                     event_sink=tmp_path / "events.jsonl")
    result = second.run_sync()
    assert result.status is RunStatus.COMPLETED
    assert final(result, second) == final(expected, plain)
    assert result.event_count == expected.event_count
    if use_memory:
        assert second.memory.export() == plain.memory.export()
    ticks = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    seqs = [e["seq"] for e in ticks
            if e["kind"] not in ("checkpoint", "run_completed", "run_cancelled")]
    assert seqs == list(range(expected.event_count))
    assert list(path.parent.glob("*.tmp")) == []


class Crashing:
    def __init__(self, tick):
        self.tick = tick
        from app.engine import RuleBehavior
        self.rules = RuleBehavior()

    def decide(self, context, rng):
        if context.tick == self.tick:
            raise ConnectionError("boom")
        return self.rules.decide(context, rng)


def test_crash_then_resume(tmp_path):
    plain = sim()
    expected = plain.run_sync()
    path = tmp_path / "run.ckpt.json"
    eng = sim(checkpoint_path=path, checkpoint_every=4, policies={"rule": Crashing(10)})
    failed = eng.run_sync()
    assert failed.status is RunStatus.FAILED and "ConnectionError" in failed.error
    assert eng.events[-1].kind == "run_failed"
    recovered = SimulationEngine.resume_from_checkpoint(path)
    assert final(recovered.run_sync(), recovered) == final(expected, plain)


def test_bad_checkpoint_rejected(tmp_path):
    path = tmp_path / "bad.json"
    for content in ("{", json.dumps({"checkpoint_version": 99})):
        path.write_text(content)
        with pytest.raises(CheckpointError):
            SimulationEngine.resume_from_checkpoint(path)


def test_untrusted_decisions_are_sanitised():
    class Rogue:
        def decide(self, context, rng):
            if context.tick == 0:
                return Decision(action="post", stance=9.0, text="x", generated_by="test")
            return Decision(action="endorse", target=10**9)

    pop = manual_population([0.0, 0.0], edges=[(0, 1), (1, 0)])
    eng = engine(pop, ticks=2, policies={"rule": Rogue()},
                 config={"activation": {"diurnal_amplitude": 0.0}})
    assert eng.run_sync().status is RunStatus.COMPLETED
    assert [p.stance for p in eng.world.posts] == [1.0, 1.0]
    assert [e.payload["action"] for e in eng.events if e.kind == "agent_act"][2:] == ["ignore", "ignore"]


def test_missing_policy_rejected():
    with pytest.raises(ValueError):
        engine(population(groups=[{"name": "a", "policy": "llm"}]))
    with pytest.raises(ValueError):
        SimulationEngine(None)


def test_limits_object_accepted():
    assert engine(governor=Limits(max_events=None)).run_sync().status is RunStatus.COMPLETED
