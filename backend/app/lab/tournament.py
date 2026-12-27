"""Decision Tournament: multi-criteria ranking of scenarios ("strategies").

Input: ``strategies`` = ``{id: {name, runs: {seed: {run_id, outcomes, metric_ids}}}}`` and
``objectives`` = ``[{metric, direction, weight, threshold?}]``. Only seeds shared by every
strategy are used. All randomness comes from a seeded PCG32. See docs/lab/methodology.md.
"""

from __future__ import annotations

import math
from statistics import fmean

from ..engine import PCG32
from .analytics import describe
from .models import LabError

CVAR_ALPHA = 0.2
EPS = 1e-12


def normalise(matrix: list[list[float]], directions: list[str], bounds=None) -> list[list[float]]:
    """Min-max per column so that 1 is best. A constant column does not discriminate (all 1).
    ``bounds`` reuses another matrix's (min, max); values may then fall outside [0, 1]."""
    bounds = bounds or column_bounds(matrix)
    out = []
    for row in matrix:
        scaled = []
        for value, direction, (low, high) in zip(row, directions, bounds):
            if high - low <= EPS:
                scaled.append(1.0)
            elif direction == "maximize":
                scaled.append((value - low) / (high - low))
            else:
                scaled.append((high - value) / (high - low))
        out.append(scaled)
    return out


def column_bounds(matrix: list[list[float]]) -> list[tuple[float, float]]:
    return [(min(column), max(column)) for column in zip(*matrix)]


def weighted_sum(normalised: list[list[float]], weights: list[float]) -> list[float]:
    total = sum(weights)
    return [sum(v * w for v, w in zip(row, weights)) / total for row in normalised]


def topsis(normalised: list[list[float]], weights: list[float]) -> list[float]:
    """Relative closeness to the ideal on the min-max normalised, weighted matrix."""
    total = sum(weights)
    weighted = [[v * w / total for v, w in zip(row, weights)] for row in normalised]
    ideal = [max(c) for c in zip(*weighted)]
    worst = [min(c) for c in zip(*weighted)]
    scores = []
    for row in weighted:
        to_ideal, to_worst = math.dist(row, ideal), math.dist(row, worst)
        scores.append(0.5 if to_ideal + to_worst <= EPS else to_worst / (to_ideal + to_worst))
    return scores


def violations(means: list[float], objectives: list[dict]) -> list[str]:
    out = []
    for value, objective in zip(means, objectives):
        limit = objective.get("threshold")
        if limit is None:
            continue
        if (value < limit) if objective["direction"] == "maximize" else (value > limit):
            out.append(objective["metric"])
    return out


def _order(scores: list[float], feasible: list[bool]) -> list[int]:
    """Indices best first: feasible before infeasible, then score; ties keep input order."""
    return sorted(range(len(scores)), key=lambda i: (not feasible[i], -scores[i], i))


def bootstrap(values: list[list[list[float]]], objectives: list[dict], n: int, seed: int) -> list[list[float]]:
    """``values[strategy][replicate][objective]``. Resamples replicate indices (the same
    ones for every strategy, preserving pairing). Returns rank probabilities."""
    count, replicates = len(values), len(values[0])
    directions = [o["direction"] for o in objectives]
    weights = [o["weight"] for o in objectives]
    rng = PCG32(seed).fork("bootstrap")
    tally = [[0] * count for _ in range(count)]
    for _ in range(n):
        picks = [rng.bounded(replicates) for _ in range(replicates)]
        means = [[fmean(strategy[r][j] for r in picks) for j in range(len(objectives))]
                 for strategy in values]
        scores = weighted_sum(normalise(means, directions), weights)
        feasible = [not violations(row, objectives) for row in means]
        for rank, index in enumerate(_order(scores, feasible)):
            tally[index][rank] += 1
    return [[c / n for c in row] for row in tally]


def tail_mean(values: list[float], direction: str, alpha: float = CVAR_ALPHA) -> float:
    """Mean of the worst ceil(alpha * n) values (CVaR-like lower tail)."""
    ordered = sorted(values, reverse=direction == "minimize")
    return fmean(ordered[: max(1, math.ceil(alpha * len(ordered)))])


def dominates(a: list[float], b: list[float], objectives: list[dict]) -> bool:
    signed = [(x - y) if o["direction"] == "maximize" else (y - x)
              for x, y, o in zip(a, b, objectives)]
    return all(d >= -EPS for d in signed) and any(d > EPS for d in signed)


def evaluate(strategies: dict, objectives: list[dict], *, iterations: int = 1000, seed: int = 0) -> dict:
    if len(strategies) < 2:
        raise LabError("a tournament needs at least two scenarios with completed runs", 409)
    if not objectives:
        raise LabError("define at least one objective")
    metrics = [o["metric"] for o in objectives]
    if len(set(metrics)) != len(metrics):
        raise LabError("each metric may appear in only one objective")
    ids = list(strategies)
    seeds = sorted(set.intersection(*(set(s["runs"]) for s in strategies.values())))
    if not seeds:
        raise LabError("scenarios share no completed replicate seeds", 409)
    values = []
    for sid in ids:
        runs = strategies[sid]["runs"]
        rows = [[runs[s]["outcomes"].get(m) for m in metrics] for s in seeds]
        if any(v is None for row in rows for v in row):
            raise LabError("an objective metric is undefined for some runs", 409)
        values.append(rows)
    directions = [o["direction"] for o in objectives]
    weights = [o["weight"] for o in objectives]
    means = [[fmean(column) for column in zip(*rows)] for rows in values]
    bounds = column_bounds(means)
    scaled = normalise(means, directions)
    scores, closeness = weighted_sum(scaled, weights), topsis(scaled, weights)
    broken = [violations(row, objectives) for row in means]
    feasible = [not b for b in broken]
    order, topsis_order = _order(scores, feasible), _order(closeness, feasible)
    probabilities = bootstrap(values, objectives, iterations, seed)

    # Downside: score every replicate against the bounds of the means.
    replicate_scores = [weighted_sum(normalise(rows, directions, bounds), weights) for rows in values]

    def evidence(i: int, j: int) -> list[str]:
        return [strategies[ids[i]]["runs"][s]["metric_ids"][metrics[j]] for s in seeds]

    table = []
    for i, sid in enumerate(ids):
        risk = {}
        for j, (metric, direction) in enumerate(zip(metrics, directions)):
            column = [row[j] for row in values[i]]
            risk[metric] = {"worst": min(column) if direction == "maximize" else max(column),
                            "cvar": tail_mean(column, direction), "kind": "estimate",
                            "evidence": evidence(i, j)}
        table.append({
            "scenario_id": sid, "name": strategies[sid]["name"],
            "means": {m: {**{k: v for k, v in describe([r[j] for r in values[i]]).items()
                             if k in ("mean", "sd", "ci95", "n", "ci_kind", "no_variation")},
                          "evidence": evidence(i, j)} for j, m in enumerate(metrics)},
            "normalised": dict(zip(metrics, scaled[i])),
            "weighted_sum": scores[i], "topsis": closeness[i],
            "rank": order.index(i) + 1, "topsis_rank": topsis_order.index(i) + 1,
            "feasible": feasible[i], "violated": broken[i],
            "rank_probability": probabilities[i], "p_first": probabilities[i][0],
            "mean_bootstrap_rank": sum(p * (r + 1) for r, p in enumerate(probabilities[i])),
            "risk": {"objectives": risk, "worst_replicate_score": min(replicate_scores[i]),
                     "cvar_score": tail_mean(replicate_scores[i], "maximize"), "kind": "estimate"},
            "run_ids": [strategies[sid]["runs"][s]["run_id"] for s in seeds],
        })

    trade_offs = []
    for i, a in enumerate(ids):
        for k, b in enumerate(ids[i + 1:], i + 1):
            verdict = ("a_dominates" if dominates(means[i], means[k], objectives) else
                       "b_dominates" if dominates(means[k], means[i], objectives) else "trade_off")
            trade_offs.append({"a": a, "b": b, "relation": verdict})

    winner = order[0]
    weight_checks = []
    for j, metric in enumerate(metrics):
        for factor in (0.8, 1.2):
            changed = [w * factor if n == j else w for n, w in enumerate(weights)]
            new_winner = _order(weighted_sum(scaled, changed), feasible)[0]
            weight_checks.append({"metric": metric, "factor": factor,
                                  "winner_id": ids[new_winner], "changed": new_winner != winner})

    result = {
        "seeds": seeds, "replicates": len(seeds), "bootstrap": {"iterations": iterations, "seed": seed},
        "objectives": objectives, "strategies": sorted(table, key=lambda row: row["rank"]),
        "ranking": [ids[i] for i in order], "topsis_ranking": [ids[i] for i in topsis_order],
        "methods_agree": order[0] == topsis_order[0], "trade_offs": trade_offs,
        "weight_sensitivity": weight_checks,
    }
    result["counterarguments"] = _counterarguments(ids, strategies, means, values, objectives,
                                                   order, probabilities, weight_checks, broken,
                                                   evidence)
    result["recommendation"] = _recommendation(ids, strategies, table, order, objectives, evidence)
    return result


def _recommendation(ids, strategies, table, order, objectives, evidence) -> list[dict]:
    winner = order[0]
    row = table[winner]
    every_run = [run for t in table for run in t["run_ids"]]
    if not row["feasible"]:
        return [{"text": "No strategy satisfies all constraints, so none is recommended.",
                 "evidence": sorted({e for i in range(len(ids))
                                     for j, o in enumerate(objectives)
                                     if o["metric"] in table[i]["violated"] for e in evidence(i, j)})}]
    name = strategies[ids[winner]]["name"]
    statements = [{
        "text": f"In this simulation '{name}' ranks first by weighted sum "
                f"(score {row['weighted_sum']:.3f}; TOPSIS rank {row['topsis_rank']}).",
        "evidence": every_run}]
    statements.append({
        "text": f"It ranked first in {row['p_first']:.0%} of bootstrap resamples of the replicates.",
        "evidence": every_run})
    for j, objective in enumerate(objectives):
        best = (max if objective["direction"] == "maximize" else min)(
            t["means"][objective["metric"]]["mean"] for t in table)
        value = row["means"][objective["metric"]]["mean"]
        if abs(value - best) <= EPS:
            statements.append({
                "text": f"It has the best mean {objective['metric']} ({value:.4g}, "
                        f"{objective['direction']}).",
                "evidence": evidence(winner, j)})
    return statements


def _counterarguments(ids, strategies, means, values, objectives, order, probabilities,
                      weight_checks, broken, evidence) -> list[dict]:
    """Rule-generated reasons for caution, each tied to evidence."""
    winner = order[0]
    name = lambda i: strategies[ids[i]]["name"]  # noqa: E731
    everything = [e for i in range(len(ids)) for j in range(len(objectives)) for e in evidence(i, j)]
    out = []
    for j, objective in enumerate(objectives):
        sign = 1 if objective["direction"] == "maximize" else -1
        best = max(range(len(ids)), key=lambda i: sign * means[i][j])
        if best != winner and sign * (means[best][j] - means[winner][j]) > EPS:
            gap = describe([a[j] - b[j] for a, b in zip(values[winner], values[best])])
            ci = gap["ci95"]
            certainty = ("there is no run-to-run variation in this difference; add replicates or "
                         "vary seeds" if gap["no_variation"]
                         else "the paired 95% CI excludes zero" if ci and (ci[0] > 0 or ci[1] < 0)
                         else "the difference is not clearly distinguishable from zero")
            out.append({"type": "winner_worse_on_objective",
                        "text": f"'{name(winner)}' is worse than '{name(best)}' on "
                                f"{objective['metric']} by {abs(gap['mean']):.4g}; {certainty}.",
                        "evidence": evidence(winner, j) + evidence(best, j)})
    for j in range(len(objectives)):
        for k in range(j + 1, len(objectives)):
            sj = 1 if objectives[j]["direction"] == "maximize" else -1
            sk = 1 if objectives[k]["direction"] == "maximize" else -1
            opposed = any(sj * (means[a][j] - means[b][j]) > EPS and sk * (means[a][k] - means[b][k]) < -EPS
                          for a in range(len(ids)) for b in range(len(ids)))
            if opposed:
                out.append({"type": "objective_conflict",
                            "text": f"{objectives[j]['metric']} and {objectives[k]['metric']} "
                                    "conflict: some strategy is better on one and worse on the other.",
                            "evidence": [e for i in range(len(ids)) for n in (j, k) for e in evidence(i, n)]})
    flips = [c for c in weight_checks if c["changed"]]
    if flips:
        out.append({"type": "weight_sensitivity",
                    "text": f"Changing a single weight by 20% changes the winner in {len(flips)} of "
                            f"{len(weight_checks)} checks.",
                    "evidence": everything})
    if probabilities[winner][0] < 0.8:
        out.append({"type": "unstable_ranking",
                    "text": f"The ranking is uncertain: '{name(winner)}' came first in only "
                            f"{probabilities[winner][0]:.0%} of bootstrap resamples.",
                    "evidence": everything})
    if len(values[0]) < 5:
        out.append({"type": "few_replicates",
                    "text": f"Only {len(values[0])} replicate(s) per strategy; uncertainty estimates "
                            "are weak.", "evidence": everything})
    for i in range(len(ids)):
        if broken[i]:
            out.append({"type": "constraint_violation",
                        "text": f"'{name(i)}' violates the threshold on {', '.join(broken[i])}.",
                        "evidence": [e for j, o in enumerate(objectives)
                                     if o["metric"] in broken[i] for e in evidence(i, j)]})
    return out
