"""Across-replicate statistics. Pure functions over plain data; standard library only.

Input: ``scenarios`` = list of ``{id, name, baseline, runs: {seed: record}}`` where a
record is ``{run_id, outcomes, metric_ids, series, clusters, usage}``.
Every number group carries a ``kind``: observed, heuristic or estimate.
"""

from __future__ import annotations

import math
from statistics import fmean, stdev

from .models import OUTCOME_METRICS

SERIES_METRICS = ("mean_opinion", "variance", "consensus", "share_support", "share_oppose",
                  "reach", "active_agents")


# ---------------------------------------------------------------- Student t

def _beta_fraction(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300

    def safe(value: float) -> float:
        return value if abs(value) > tiny else tiny

    c, d = 1.0, 1.0 / safe(1.0 - (a + b) * x / (a + 1.0))
    result = d
    for m in range(1, 500):
        for coefficient in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 / safe(1.0 + coefficient * d)
            c = safe(1.0 + coefficient / c)
            result *= d * c
        if abs(d * c - 1.0) < 1e-15:
            break
    return result


def incomplete_beta(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_fraction(a, b, x) / a
    return 1.0 - front * _beta_fraction(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    tail = 0.5 * incomplete_beta(df / 2, 0.5, df / (df + t * t))
    return 1.0 - tail if t >= 0 else tail


def t_quantile(p: float, df: float) -> float:
    if not 0 < p < 1 or df <= 0:
        raise ValueError("need 0 < p < 1 and df > 0")
    if p < 0.5:
        return -t_quantile(1 - p, df)
    low, high = 0.0, 1.0
    while t_cdf(high, df) < p:
        high *= 2
    for _ in range(200):
        middle = (low + high) / 2
        if t_cdf(middle, df) < p:
            low = middle
        else:
            high = middle
        if high - low < 1e-12 * max(1.0, high):
            break
    return (low + high) / 2


# ---------------------------------------------------------------- basic statistics

FLAT = 1e-12  # replicates this close together count as equal
G_CAVEAT = ("Hedges' g is standardised by run-to-run variation of the simulation, not by "
            "real-world variation; large g can accompany tiny absolute differences. Read the "
            "absolute difference first.")

def describe(values: list[float]) -> dict:
    """Mean, sample SD (between-run variability) and a t-based 95% CI (needs n >= 2).
    The interval is always an estimate, whatever the kind of the values. ``no_variation``
    marks equal replicates, whose zero-width interval does not mean certainty."""
    n = len(values)
    if not n:
        return {"n": 0, "mean": None, "sd": None, "ci95": None, "min": None, "max": None,
                "ci_kind": "estimate", "no_variation": False}
    mean = fmean(values)
    sd = stdev(values) if n > 1 else None
    ci = None
    if sd is not None:
        half = t_quantile(0.975, n - 1) * sd / math.sqrt(n)
        ci = [mean - half, mean + half]
    return {"n": n, "mean": mean, "sd": sd, "ci95": ci, "min": min(values), "max": max(values),
            "ci_kind": "estimate", "no_variation": n > 1 and max(values) - min(values) <= FLAT}


def hedges_g(treatment: list[float], baseline: list[float]) -> float | None:
    """Standardised mean difference with the small-sample correction (independent groups,
    pooled SD). None if either group has fewer than 2 values or there is no spread."""
    n1, n2 = len(treatment), len(baseline)
    if n1 < 2 or n2 < 2:
        return None
    pooled = math.sqrt(((n1 - 1) * stdev(treatment) ** 2 + (n2 - 1) * stdev(baseline) ** 2)
                       / (n1 + n2 - 2))
    if pooled <= 1e-12:
        return None
    return (fmean(treatment) - fmean(baseline)) / pooled * (1 - 3 / (4 * (n1 + n2) - 9))


def _values(runs: dict, metric: str, seeds=None) -> list[float]:
    keys = sorted(runs) if seeds is None else seeds
    return [runs[s]["outcomes"][metric] for s in keys if runs[s]["outcomes"].get(metric) is not None]


def paired_effect(runs: dict, baseline_runs: dict, metric: str) -> dict:
    """Scenario minus baseline. The CI is on within-seed differences (replicate r of every
    scenario shares a seed)."""
    seeds = [s for s in sorted(set(runs) & set(baseline_runs))
             if runs[s]["outcomes"].get(metric) is not None
             and baseline_runs[s]["outcomes"].get(metric) is not None]
    a, b = _values(runs, metric, seeds), _values(baseline_runs, metric, seeds)
    diff = describe([x - y for x, y in zip(a, b)])
    return {"difference": diff["mean"], "ci95": diff["ci95"], "n_pairs": len(seeds),
            "hedges_g": hedges_g(a, b), "kind": "estimate",
            "ci_kind": "estimate", "no_variation": diff["no_variation"],
            "evidence": [runs[s]["metric_ids"][metric] for s in seeds]
            + [baseline_runs[s]["metric_ids"][metric] for s in seeds]}


# ---------------------------------------------------------------- experiment level

def _dynamics(runs: dict) -> list[dict]:
    series = [{row["tick"]: row for row in runs[s]["series"]} for s in sorted(runs)]
    ticks = sorted(set.intersection(*(set(s) for s in series))) if series else []
    out = []
    for tick in ticks:
        row = {"tick": tick}
        for metric in SERIES_METRICS:
            stats = describe([s[tick][metric] for s in series])
            row[metric] = {"mean": stats["mean"], "ci95": stats["ci95"]}
        out.append(row)
    return out


def _clusters(runs: dict) -> list[dict]:
    """Clusters matched across replicates by size rank (largest first). Approximate."""
    ranked = [sorted(runs[s]["clusters"], key=lambda c: -c["size"]) for s in sorted(runs)]
    out = []
    for rank in range(max((len(r) for r in ranked), default=0)):
        members = [r[rank] for r in ranked if len(r) > rank]
        out.append({"rank": rank + 1, "replicates": len(members),
                    "mean_size": fmean(c["size"] for c in members),
                    "mean_behaviour": {k: fmean(c["mean"][k] for c in members)
                                       for k in members[0]["mean"]},
                    "kind": "heuristic"})
    return out


def _execution(runs: dict) -> dict:
    records = [runs[s] for s in sorted(runs)]
    latencies = [r["usage"].get("totals", {}).get("latency_p95_s") for r in records]
    latencies = [v for v in latencies if v is not None]
    return {
        "llm_calls": {"value": sum(_values(runs, "llm_calls")), "kind": "observed"},
        "llm_tokens": {"value": sum(_values(runs, "llm_tokens")), "kind": "observed"},
        "llm_cost": {"value": sum(_values(runs, "llm_cost")), "kind": "estimate"},
        "llm_latency_p95_s": {"value": max(latencies) if latencies else None, "kind": "observed"},
        "wall_seconds_per_run": {**describe([r["usage"].get("wall_seconds", 0.0) for r in records]),
                                 "kind": "observed"},
    }


def compare(scenarios: list[dict]) -> dict:
    baseline = next((s for s in scenarios if s["baseline"]), None)
    out = []
    for scenario in scenarios:
        runs = scenario["runs"]
        metrics = {}
        for name, kind in OUTCOME_METRICS.items():
            values = _values(runs, name)
            metrics[name] = {
                **describe(values), "kind": kind,
                "values": {str(s): runs[s]["outcomes"].get(name) for s in sorted(runs)},
                "evidence": [runs[s]["metric_ids"][name] for s in sorted(runs)]}
        histograms = [runs[s]["series"][-1]["opinion_histogram"] for s in sorted(runs)
                      if runs[s]["series"]]
        entry = {
            "scenario_id": scenario["id"], "name": scenario["name"],
            "baseline": scenario["baseline"], "replicates": len(runs),
            "run_ids": [runs[s]["run_id"] for s in sorted(runs)], "seeds": sorted(runs),
            "metrics": metrics,
            "opinion_histogram": {"mean_counts": [fmean(c) for c in zip(*histograms)],
                                  "kind": "observed"},
            "dynamics": {"series": _dynamics(runs), "ci_kind": "estimate"},
            "behaviour_clusters": _clusters(runs),
            "execution": _execution(runs),
        }
        if baseline and scenario is not baseline:
            entry["effects_vs_baseline"] = {
                name: paired_effect(runs, baseline["runs"], name) for name in OUTCOME_METRICS}
        out.append(entry)
    return {"baseline_id": baseline["id"] if baseline else None, "scenarios": out,
            "method": "mean and sample SD across replicates; 95% CI from Student t; effects are "
                      "paired by seed, Hedges' g uses the pooled SD",
            "llm_interpretation": None}


# ---------------------------------------------------------------- sensitivity

def slope(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope."""
    if len({x for x, _ in points}) < 2:
        return None
    mx, my = fmean(x for x, _ in points), fmean(y for _, y in points)
    return sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x, _ in points)


def sensitivity(scenarios: list[dict], reference_id: str, metrics: list[str]) -> list[dict]:
    """One-at-a-time effects. ``scenarios`` additionally carry ``effective`` (every
    parameter's value) and ``intervention_key``. Only scenarios that differ from the
    reference in exactly one parameter (and not in interventions) are used."""
    reference = next(s for s in scenarios if s["id"] == reference_id)
    varied: dict[str, list[dict]] = {}
    for scenario in scenarios:
        if scenario is reference or scenario["intervention_key"] != reference["intervention_key"]:
            continue
        different = [k for k, v in scenario["effective"].items() if v != reference["effective"][k]]
        if len(different) == 1:
            varied.setdefault(different[0], []).append(scenario)
    out = []
    for parameter, group in sorted(varied.items()):
        members = sorted([reference, *group], key=lambda s: float(s["effective"][parameter]))
        effects = {}
        for metric in metrics:
            points, rows, evidence = [], [], []
            for scenario in members:
                values = _values(scenario["runs"], metric)
                if not values:
                    continue
                points.append((float(scenario["effective"][parameter]), fmean(values)))
                rows.append({"value": scenario["effective"][parameter], "mean": fmean(values),
                             "n": len(values), "scenario_id": scenario["id"]})
                evidence += [scenario["runs"][s]["metric_ids"][metric] for s in sorted(scenario["runs"])]
            means = [m for _, m in points]
            effects[metric] = {"points": rows, "slope": slope(points),
                               "range": max(means) - min(means) if means else None,
                               "kind": "estimate", "evidence": evidence}
        out.append({"parameter": parameter, "effects": effects})
    return out
