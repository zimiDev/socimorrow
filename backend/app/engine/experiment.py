"""ExperimentRunner: scenarios x replications on one shared population.

Replicate ``r`` of every scenario uses seed ``base_seed + r`` (common random
numbers), so scenario differences within a replicate are paired comparisons.
The population is built once from ``population_seed`` (default ``base_seed``).
"""

from __future__ import annotations

import itertools
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .config import make_config
from .governor import Limits
from .interventions import validate
from .population import Population, PopulationEngine, PopulationSpec
from .simulation import SimulationEngine


@dataclass
class Scenario:
    name: str
    parameters: dict = field(default_factory=dict)  # config overrides, e.g. {"influence.mu": 0.3}
    interventions: list = field(default_factory=list)
    baseline: bool = False


@dataclass
class RunRecord:
    scenario: str
    replicate: int
    seed: int
    status: str
    series: list
    summary: dict
    log_hash: str
    manifest: dict
    error: str | None = None


@dataclass
class ExperimentResult:
    population_hash: str
    base_seed: int
    runs: list[RunRecord]

    def by_scenario(self) -> dict[str, list[RunRecord]]:
        grouped: dict[str, list[RunRecord]] = {}
        for run in self.runs:
            grouped.setdefault(run.scenario, []).append(run)
        return grouped


def parameter_sweep(grid: dict[str, list], base: Scenario | None = None) -> list[Scenario]:
    """One scenario per point of the cartesian product of ``grid`` values."""
    base = base or Scenario("sweep")
    scenarios = []
    for values in itertools.product(*grid.values()):
        point = dict(zip(grid, values))
        label = ",".join(f"{k}={v}" for k, v in point.items())
        scenarios.append(Scenario(f"{base.name}[{label}]", {**base.parameters, **point},
                                  list(base.interventions)))
    return scenarios


class ExperimentRunner:
    def __init__(self, population: PopulationSpec | dict | Population, scenarios: list[Scenario],
                 *, replications: int = 1, base_seed: int = 0, population_seed: int | None = None,
                 config: dict | None = None, limits: Limits | dict | None = None,
                 policies: dict | None = None, max_workers: int = 1) -> None:
        if replications < 1 or max_workers < 1:
            raise ValueError("replications and max_workers must be at least 1")
        if not scenarios:
            raise ValueError("at least one scenario is required")
        if len({s.name for s in scenarios}) != len(scenarios):
            raise ValueError("scenario names must be unique")
        if sum(s.baseline for s in scenarios) > 1:
            raise ValueError("only one scenario can be the baseline")
        if not isinstance(population, Population):
            seed = base_seed if population_seed is None else population_seed
            population = PopulationEngine().build(population, seed)
        self.population = population
        self.scenarios = scenarios
        self.replications = replications
        self.base_seed = base_seed
        self.config = config or {}
        self.limits = limits
        self.policies = policies
        self.max_workers = max_workers
        for scenario in scenarios:  # fail before running anything
            self._scenario_config(scenario)
            for spec in scenario.interventions:
                validate(spec)

    def _scenario_config(self, scenario: Scenario) -> dict:
        return make_config(scenario.parameters, base=make_config(self.config))

    def _run_one(self, job: tuple[Scenario, int]) -> RunRecord:
        scenario, replicate = job
        seed = self.base_seed + replicate
        engine = SimulationEngine(
            self.population, self._scenario_config(scenario), seed=seed,
            interventions=scenario.interventions, governor=self.limits,
            policies=self.policies, keep_events=False)
        result = engine.run_sync()
        return RunRecord(scenario.name, replicate, seed, result.status.value, result.series,
                         result.summary, result.log_hash, engine.manifest(), result.error)

    def run(self) -> ExperimentResult:
        """Blocking. Call from a thread when inside an event loop.

        ``max_workers`` uses threads: it helps I/O-bound (LLM) policies, not
        CPU-bound rule runs, which share the interpreter lock."""
        jobs = [(s, r) for s in self.scenarios for r in range(self.replications)]
        if self.max_workers == 1:
            runs = [self._run_one(job) for job in jobs]
        else:
            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                runs = list(pool.map(self._run_one, jobs))
        return ExperimentResult(self.population.hash, self.base_seed, runs)
