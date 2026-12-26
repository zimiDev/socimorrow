"""MetricsCollector: per-tick and run-level metrics."""

from __future__ import annotations

import numpy as np

from .rng import PCG32
from .world import WorldState

# observed: counted directly in the simulation; heuristic: a modelling summary whose
# definition involves a judgement call; estimate: approximates something external.
METRIC_KINDS = {
    "mean_opinion": "observed", "median_opinion": "observed", "opinion_histogram": "observed",
    "share_support": "heuristic", "share_oppose": "heuristic", "share_neutral": "heuristic",
    "variance": "observed", "bimodality_coefficient": "heuristic", "consensus": "heuristic",
    "posts": "observed", "replies": "observed", "endorsements": "observed", "reach": "observed",
    "diffusion_depth": "observed", "active_agents": "observed", "opinion_change": "observed",
    "llm_calls": "observed", "llm_tokens": "observed", "llm_cost": "estimate",
    "llm_latency": "observed", "behaviour_clusters": "heuristic", "time_to_consensus": "heuristic",
}


def bimodality_coefficient(values: np.ndarray) -> float | None:
    """Sarle's coefficient with small-sample corrections; None if undefined (n < 4 or no spread)."""
    n = len(values)
    if n < 4:
        return None
    centred = values - values.mean()
    m2 = float(np.mean(centred ** 2))
    if m2 <= 1e-18:
        return None
    g1 = float(np.mean(centred ** 3)) / m2 ** 1.5
    g2 = float(np.mean(centred ** 4)) / m2 ** 2 - 3.0
    skew = g1 * (n * (n - 1)) ** 0.5 / (n - 2)
    kurtosis = ((n + 1) * g2 + 6) * (n - 1) / ((n - 2) * (n - 3))
    return (skew ** 2 + 1) / (kurtosis + 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)))


def opinion_metrics(opinions, consensus_band: float = 0.1, support_threshold: float = 0.2) -> dict:
    x = np.asarray(opinions, dtype=float)
    median = float(np.median(x))
    histogram = np.histogram(x, bins=10, range=(-1.0, 1.0))[0]
    support = float(np.mean(x > support_threshold))
    oppose = float(np.mean(x < -support_threshold))
    return {
        "mean_opinion": float(x.mean()),
        "median_opinion": median,
        "opinion_histogram": [int(v) for v in histogram],
        "share_support": support,
        "share_oppose": oppose,
        "share_neutral": float(np.mean(np.abs(x) <= support_threshold)),
        "variance": float(x.var()),
        "bimodality_coefficient": bimodality_coefficient(x),
        "consensus": float(np.mean(np.abs(x - median) <= consensus_band)),
    }


def kmeans(vectors: np.ndarray, k: int, rng: PCG32, iterations: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """k-means++ initialisation then Lloyd iterations. Returns (labels, centres)."""
    n = len(vectors)
    k = min(k, n)
    centres = [vectors[rng.bounded(n)]]
    while len(centres) < k:
        distance = np.min([((vectors - c) ** 2).sum(axis=1) for c in centres], axis=0)
        if distance.sum() <= 0:
            break
        centres.append(vectors[rng.weighted_index(distance.tolist())])
    centre = np.array(centres)
    labels = np.full(n, -1)
    for _ in range(iterations):
        new_labels = ((vectors[:, None, :] - centre[None, :, :]) ** 2).sum(axis=2).argmin(axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for c in range(len(centre)):
            if np.any(labels == c):
                centre[c] = vectors[labels == c].mean(axis=0)
    return labels, centre


BEHAVIOUR_FEATURES = ("activations", "posts", "replies", "endorsements", "seen", "opinion_change")


def behaviour_clusters(world: WorldState, k: int, rng: PCG32) -> list[dict]:
    raw = np.array([[a.stats[f] for f in BEHAVIOUR_FEATURES] for a in world.agents], dtype=float)
    std = raw.std(axis=0)
    scaled = (raw - raw.mean(axis=0)) / np.where(std > 0, std, 1.0)
    labels, centres = kmeans(scaled, k, rng)
    clusters = []
    for c in range(len(centres)):
        members = raw[labels == c]
        if len(members):
            clusters.append({"size": int(len(members)),
                             "mean": {f: float(v) for f, v in zip(BEHAVIOUR_FEATURES, members.mean(axis=0))}})
    return clusters


class MetricsCollector:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.series: list[dict] = []
        self.clusters: list[dict] = []

    def collect(self, world: WorldState, tick: int, tick_counts: dict) -> dict:
        row = {"tick": tick, **opinion_metrics([a.opinion for a in world.agents],
                                               self.config["consensus_band"],
                                               self.config["support_threshold"])}
        row.update(tick_counts)
        row["diffusion_depth"] = max((p.depth for p in world.posts), default=0)
        self.series.append(row)
        return row

    def run_summary(self) -> dict:
        final = dict(self.series[-1]) if self.series else {}
        time_to_consensus = next((row["tick"] for row in self.series
                                  if row["consensus"] >= self.config["consensus_share"]), None)
        totals = {key: sum(row[key] for row in self.series)
                  for key in ("posts", "replies", "endorsements", "reach", "llm_calls",
                              "llm_tokens", "llm_cost", "llm_latency")}
        return {"final": final, "totals": totals, "time_to_consensus": time_to_consensus,
                "behaviour_clusters": self.clusters, "kinds": METRIC_KINDS}

    def to_dict(self) -> dict:
        return {"series": self.series, "clusters": self.clusters}

    def restore(self, data: dict) -> None:
        self.series = list(data["series"])
        self.clusters = list(data["clusters"])
