"""Default simulation configuration. Every value is recorded in the run manifest."""

from __future__ import annotations

import copy

DEFAULT_CONFIG = {
    "ticks": 48,
    "topic": "the proposal",
    "clock": {"tick_hours": 1.0, "start_hour": 8.0},
    "activation": {"diurnal_amplitude": 0.5, "peak_hour": 20.0},
    "feed": {"size": 8, "window": 24, "half_life": 6.0,
             "w_recency": 1.0, "w_influence": 0.5, "w_homophily": 0.5},
    "influence": {"mu": 0.15, "eps_min": 0.2, "eps_max": 0.8, "repulsion": False,
                  "rejection_threshold": 1.2, "mu_repulsion": 0.05},
    "behavior": {"base_post": 0.08, "base_reply": 0.10, "base_endorse": 0.30, "stance_noise": 0.05},
    "metrics": {"consensus_band": 0.1, "consensus_share": 0.9, "support_threshold": 0.2, "clusters_k": 3},
}


def make_config(overrides: dict | None = None, base: dict | None = None) -> dict:
    """Merge overrides (nested dicts or dotted keys such as ``influence.mu``) into ``base`` (default: the defaults)."""
    config = copy.deepcopy(base or DEFAULT_CONFIG)

    def apply(target: dict, key: str, value, path: str) -> None:
        head, _, rest = key.partition(".")
        if head not in target:
            raise ValueError(f"unknown configuration key: {path}{key}")
        if rest:
            if not isinstance(target[head], dict):
                raise ValueError(f"unknown configuration key: {path}{key}")
            apply(target[head], rest, value, f"{path}{head}.")
        elif isinstance(target[head], dict):
            if not isinstance(value, dict):
                raise ValueError(f"configuration key {path}{key} expects a mapping")
            for k, v in value.items():
                apply(target[head], k, v, f"{path}{head}.")
        else:
            expected = type(target[head])
            if expected is float and type(value) is int:
                value = float(value)
            if type(value) is not expected:
                raise ValueError(f"configuration key {path}{key} expects {expected.__name__}")
            target[head] = value

    for key, value in (overrides or {}).items():
        apply(config, key, value, "")
    if config["ticks"] < 1 or config["feed"]["size"] < 0 or config["feed"]["half_life"] <= 0:
        raise ValueError("ticks and feed.half_life must be positive; feed.size must not be negative")
    return config
