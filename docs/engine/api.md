# Engine Python API (`app.engine`)

The native engine can be used directly, without Flask, the database or a model provider. Run
from `backend/` after `uv sync`. Model equations are in [`models.md`](models.md).

The code blocks below form one script, run in order. The printed values are from one run on
CPython 3.12.16, Linux x86_64, engine `1.0.0-dev`; see
[determinism limits](models.md#determinism-and-its-limits). The engine is pre-release
(`ENGINE_VERSION` is `1.0.0-dev`) and this API may change.

## One simulation

```python
from app.engine import PopulationEngine, SimulationEngine

population = PopulationEngine().build({"size": 60}, 5)   # spec, population seed
interventions = [
    {"type": "inject_post", "tick": 2, "stance": 0.6, "target": {"fraction": 0.3}},
    {"type": "shift_opinion", "tick": 8, "delta": 0.1, "target": {"fraction": 0.5}},
    {"type": "exposure_boost", "tick": 4, "stance": 0.5, "duration": 10, "extra_slots": 2},
]
sim = SimulationEngine(population, {"ticks": 16}, seed=3, interventions=interventions)
result = sim.run_sync()

print(result.status.value, result.ticks_completed, result.event_count)  # completed 16 614
print(result.log_hash[:16])                                             # 6ace74a51204d3a1
print(round(result.summary["final"]["mean_opinion"], 4))                # 0.0692
print(result.summary["totals"]["posts"])                                # 14
print(sim.manifest()["deterministic"])                                  # True

again = SimulationEngine(population, {"ticks": 16}, seed=3, interventions=interventions)
assert again.run_sync().log_hash == result.log_hash
```

* `SimulationEngine(population, config, *, seed, interventions, governor, policies, memory,
  observers, checkpoint_path, checkpoint_every, event_sink, keep_events, concurrency,
  agent_timeout, on_agent_error)`. The population is copied; runs never change it.
* `config` overrides `DEFAULT_CONFIG`, as nested dicts or dotted keys (`"influence.mu"`).
  Unknown keys raise `ValueError`.
* `run_sync()` wraps `await run()`. An engine runs once. Call it from a thread if you are
  already inside an event loop.
* `result` is a `RunResult`: `status`, `ticks_completed`, `series` (one metrics row per tick),
  `summary`, `log_hash`, `event_count`, `agent_steps`, `error`.
* `observers` are called with every `Event`; an exception in an observer is logged and ignored.
* `pause()`, `resume()` and `cancel()` may be called from another thread. Pause takes effect
  between ticks.

## Checkpoint and resume

```python
import os, tempfile

path = os.path.join(tempfile.mkdtemp(), "checkpoint.json")
first = SimulationEngine(population, {"ticks": 16}, seed=3, interventions=interventions,
                         checkpoint_path=path, checkpoint_every=2)
first.observers.append(lambda e: e.kind == "tick_end" and e.tick == 3 and first.cancel())
print(first.run_sync().status.value)                                    # cancelled

resumed = SimulationEngine.resume_from_checkpoint(path).run_sync()
print(resumed.status.value, resumed.log_hash == result.log_hash)        # completed True
```

Policies, memory, observers and sinks are not saved; pass them again when resuming. A checkpoint
written by another engine version is refused.

## Experiments: scenarios and replicates

```python
from app.engine import ExperimentRunner, Scenario, parameter_sweep

runner = ExperimentRunner(
    {"size": 50},
    [Scenario("base", baseline=True),
     Scenario("campaign", interventions=[
         {"type": "inject_post", "tick": 1, "stance": 0.5, "target": {"fraction": 0.5}}])],
    replications=3, base_seed=100, config={"ticks": 6})

for name, runs in runner.run().by_scenario().items():
    print(name, [r.seed for r in runs],
          [round(r.summary["final"]["mean_opinion"], 4) for r in runs])
# base [100, 101, 102] [-0.0301, -0.0259, -0.0277]
# campaign [100, 101, 102] [-0.0279, -0.0222, -0.0242]

scenarios = parameter_sweep({"influence.mu": [0.0, 0.5], "feed.size": [2, 4]})
print(len(scenarios), scenarios[0].name)   # 4 sweep[influence.mu=0.0,feed.size=2]
```

All scenarios share one population, and replicate `r` uses seed `base_seed + r`, so compare them
as paired observations. Statistics across replicates and the Decision Tournament are part of the
lab layer (`app.lab`), not the engine.

## Limits

```python
limited = SimulationEngine(population, {"ticks": 16}, seed=3, governor={"max_events": 100})
stopped = limited.run_sync()
print(stopped.status.value, stopped.error)
# cancelled budget exceeded for events: 101 > 100
```

`governor` accepts a dict, a `Limits` or a `ResourceGovernor`. A run that exceeds a limit ends as
`cancelled`, not `failed`.

## Custom policies

An agent's `policy` name selects an object in `policies`. It needs `decide(context, rng)` or
`async adecide(context, rng)` and returns a `Decision`. `rule` is always registered.

```python
from app.engine import Decision

class Optimist:
    def decide(self, context, rng):
        return Decision(action="post", stance=context.opinion, text="I posted.")

custom = PopulationEngine().build({"size": 20, "groups": [{"name": "g", "policy": "mine"}]}, 1)
own = SimulationEngine(custom, {"ticks": 4}, seed=1, policies={"mine": Optimist()})
outcome = own.run_sync()
print(outcome.status.value, outcome.summary["totals"]["posts"])   # completed 17
print(own.manifest()["deterministic"])                            # False
```

The manifest marks a run deterministic only when every agent uses the built-in rule policy. In the
current influence model a policy does not change the agent's own opinion.

## Other exports

`InMemoryMemory` and `SQLiteMemory` (optional agent memory), `AsyncPolicy`, the network
generators (`watts_strogatz`, `erdos_renyi`, `barabasi_albert`, `stochastic_block`),
`opinion_metrics`, `bimodality_coefficient`, `kmeans` and `PCG32`. See
`backend/app/engine/__init__.py`, and `backend/tests/engine/` for more usage.
