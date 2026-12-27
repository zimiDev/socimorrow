import pytest

from app.engine import ExperimentRunner, Scenario, parameter_sweep

SPEC = {"size": 50}
CAMPAIGN = [{"type": "inject_post", "tick": 1, "stance": 0.5, "target": {"fraction": 0.5}}]


def runner(**kwargs):
    scenarios = [Scenario("base", baseline=True), Scenario("campaign", interventions=CAMPAIGN)]
    options = {"replications": 3, "base_seed": 100, "config": {"ticks": 6}, **kwargs}
    return ExperimentRunner(SPEC, scenarios, **options)


def test_shared_population_and_replicate_seeds():
    result = runner().run()
    assert [(r.scenario, r.replicate, r.seed) for r in result.runs] == [
        (s, r, 100 + r) for s in ("base", "campaign") for r in range(3)]
    assert {r.manifest["population_hash"] for r in result.runs} == {result.population_hash}
    assert {r.status for r in result.runs} == {"completed"}
    grouped = result.by_scenario()
    assert len({r.log_hash for r in grouped["base"]}) == 3
    assert all(a.log_hash != b.log_hash for a, b in zip(grouped["base"], grouped["campaign"]))


def test_parallel_equals_serial():
    serial = runner().run()
    parallel = runner(max_workers=4).run()
    assert [r.log_hash for r in serial.runs] == [r.log_hash for r in parallel.runs]


def test_parameter_sweep():
    scenarios = parameter_sweep({"influence.mu": [0.0, 0.5], "feed.size": [2, 4]})
    assert len(scenarios) == 4 and scenarios[0].name == "sweep[influence.mu=0.0,feed.size=2]"
    result = ExperimentRunner(SPEC, scenarios, config={"ticks": 4, "influence": {"eps_min": 0.3}}).run()
    configs = [r.manifest["config"] for r in result.runs]
    assert [(c["influence"]["mu"], c["feed"]["size"]) for c in configs] == [
        (0.0, 2), (0.0, 4), (0.5, 2), (0.5, 4)]
    assert all(c["influence"]["eps_min"] == 0.3 for c in configs)
    assert result.runs[0].summary["totals"]["posts"] >= 0
    assert all(row["opinion_change"] == 0 for row in result.runs[0].series)


def test_limits_apply_per_run_and_bad_input_rejected():
    result = runner(limits={"max_events": 10}).run()
    assert {r.status for r in result.runs} == {"cancelled"}
    with pytest.raises(ValueError):
        ExperimentRunner(SPEC, [Scenario("a", {"influence.typo": 1})])
    with pytest.raises(ValueError):
        ExperimentRunner(SPEC, [Scenario("a"), Scenario("a")])
    with pytest.raises(ValueError):
        ExperimentRunner(SPEC, [])
