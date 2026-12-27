"""Statistics and tournament arithmetic against hand-computed values."""

import math

import pytest

from app.lab import analytics, tournament
from app.lab.models import LabError
from app.lab.report import hypothesis_outcome


@pytest.mark.parametrize("p, df, expected", [
    (0.975, 1, 12.706205), (0.975, 2, 4.302653), (0.975, 4, 2.776445),
    (0.975, 29, 2.045230), (0.95, 10, 1.812461), (0.025, 4, -2.776445),
])
def test_t_quantile_matches_tables(p, df, expected):
    assert analytics.t_quantile(p, df) == pytest.approx(expected, abs=1e-5)


def test_describe_confidence_interval():
    stats = analytics.describe([1, 2, 3, 4, 5])
    assert stats["mean"] == 3 and stats["sd"] == pytest.approx(math.sqrt(2.5))
    half = 2.776445 * math.sqrt(2.5) / math.sqrt(5)
    assert stats["ci95"] == pytest.approx([3 - half, 3 + half], abs=1e-5)
    assert analytics.describe([1.0])["ci95"] is None
    assert analytics.describe([])["mean"] is None


def test_hedges_g():
    # means 4 and 2, pooled SD 1, correction 1 - 3/(4*6 - 9) = 0.8
    assert analytics.hedges_g([3, 4, 5], [1, 2, 3]) == pytest.approx(1.6)
    assert analytics.hedges_g([1, 1], [1, 1]) is None
    assert analytics.hedges_g([1], [1, 2]) is None


def test_paired_effect_uses_shared_seeds():
    def runs(values):
        return {s: {"outcomes": {"m": v}, "metric_ids": {"m": f"met_{v}"}} for s, v in values.items()}

    effect = analytics.paired_effect(runs({0: 3, 1: 5, 2: 7, 9: 100}), runs({0: 1, 1: 2, 2: 3}), "m")
    assert effect["difference"] == 3 and effect["n_pairs"] == 3  # differences 2, 3, 4
    half = 4.302653 * 1 / math.sqrt(3)
    assert effect["ci95"] == pytest.approx([3 - half, 3 + half], abs=1e-5)


def test_slope():
    assert analytics.slope([(0, 1), (1, 3), (2, 5)]) == pytest.approx(2)
    assert analytics.slope([(1, 1), (1, 2)]) is None


def test_hypothesis_rule():
    def outcome(ci, direction="increase", minimum=0):
        return hypothesis_outcome({"ci95": ci}, direction, minimum)

    assert outcome([0.1, 0.2]) == "supported"
    assert outcome([-0.2, -0.1]) == "not supported"
    assert outcome([-0.1, 0.1]) == "inconclusive"
    assert outcome([-0.2, -0.1], "decrease") == "supported"
    assert outcome([0.1, 0.2], minimum=0.5) == "not supported"
    assert hypothesis_outcome(None, "increase", 0) == "inconclusive"


OBJECTIVES = [{"metric": "reach", "direction": "maximize", "weight": 0.6},
              {"metric": "variance", "direction": "minimize", "weight": 0.4}]


def strategy(name, rows):
    return {"name": name, "runs": {
        seed: {"run_id": f"run_{name}{seed}", "outcomes": {"reach": x, "variance": y},
               "metric_ids": {"reach": f"met_{name}x{seed}", "variance": f"met_{name}y{seed}"}}
        for seed, (x, y) in enumerate(rows)}}


def test_weighted_sum_and_topsis_by_hand():
    result = tournament.evaluate(
        {"a": strategy("a", [(10, 5)]), "b": strategy("b", [(20, 10)]),
         "c": strategy("c", [(15, 0)])}, OBJECTIVES, iterations=100)
    rows = {s["scenario_id"]: s for s in result["strategies"]}
    assert [rows[k]["weighted_sum"] for k in "abc"] == pytest.approx([0.2, 0.6, 0.7])
    expected_a = 0.2 / (0.2 + math.sqrt(0.4))
    assert [rows[k]["topsis"] for k in "abc"] == pytest.approx([expected_a, 0.6, 0.625])
    assert result["ranking"] == ["c", "b", "a"] and result["topsis_ranking"] == ["c", "b", "a"]
    relations = {(t["a"], t["b"]): t["relation"] for t in result["trade_offs"]}
    assert relations == {("a", "b"): "trade_off", ("a", "c"): "b_dominates",
                         ("b", "c"): "trade_off"}


def test_thresholds_make_strategies_infeasible():
    objectives = [OBJECTIVES[0], {**OBJECTIVES[1], "threshold": 4}]
    result = tournament.evaluate(
        {"a": strategy("a", [(10, 3)]), "b": strategy("b", [(20, 10)])}, objectives, iterations=100)
    assert result["ranking"] == ["a", "b"]
    assert result["strategies"][1]["violated"] == ["variance"]
    assert any(c["type"] == "constraint_violation" for c in result["counterarguments"])


def test_bootstrap_is_seeded_and_reports_instability():
    strategies = {"a": strategy("a", [(10, 1), (30, 1), (20, 1), (25, 1)]),
                  "b": strategy("b", [(20, 1), (21, 1), (22, 1), (23, 1)])}
    first = tournament.evaluate(strategies, OBJECTIVES, iterations=500, seed=3)
    assert first == tournament.evaluate(strategies, OBJECTIVES, iterations=500, seed=3)
    other = tournament.evaluate(strategies, OBJECTIVES, iterations=500, seed=4)
    p = {s["scenario_id"]: s["p_first"] for s in first["strategies"]}
    assert sum(p.values()) == pytest.approx(1) and 0 < p["a"] < 1
    assert p != {s["scenario_id"]: s["p_first"] for s in other["strategies"]}
    dominant = tournament.evaluate(
        {"a": strategy("a", [(9, 1), (10, 1)]), "b": strategy("b", [(1, 2), (2, 2)])},
        OBJECTIVES, iterations=200)
    assert dominant["strategies"][0]["p_first"] == 1.0


def test_risk_tail():
    values = [5, 1, 4, 2, 3, 6, 7, 8, 9, 10]
    assert tournament.tail_mean(values, "maximize") == 1.5
    assert tournament.tail_mean(values, "minimize") == 9.5


def test_tournament_input_errors():
    with pytest.raises(LabError):
        tournament.evaluate({"a": strategy("a", [(1, 1)])}, OBJECTIVES)
    two = {"a": strategy("a", [(1, 1)]), "b": strategy("b", [(2, 2)])}
    with pytest.raises(LabError):
        tournament.evaluate(two, [])
    with pytest.raises(LabError):
        tournament.evaluate(two, [OBJECTIVES[0], OBJECTIVES[0]])
