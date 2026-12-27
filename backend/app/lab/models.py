"""Domain entities: ids, limits, strict input schemas and validation.

Entities are stored and returned as plain dicts; the schemas here are the
contract for what a client may send. Unknown fields are always rejected.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from ..engine import DEFAULT_CONFIG, PopulationSpec, make_config
from ..engine.interventions import validate as validate_engine_intervention
from ..providers.structured import validate as validate_schema

SCHEMA_VERSION = 1

PREFIXES = {
    "workspace": "ws_", "experiment": "exp_", "hypothesis": "hyp_", "population": "pop_",
    "scenario": "scn_", "intervention": "int_", "run": "run_", "observation": "obs_",
    "metric": "met_", "tournament": "tour_", "report": "rep_",
}

# Final-value metrics available to hypotheses, analytics and tournaments, with their kind.
OUTCOME_METRICS = {
    "mean_opinion": "observed", "median_opinion": "observed", "share_support": "heuristic",
    "share_oppose": "heuristic", "share_neutral": "heuristic", "variance": "observed",
    "bimodality_coefficient": "heuristic", "consensus": "heuristic", "diffusion_depth": "observed",
    "posts": "observed", "replies": "observed", "endorsements": "observed", "reach": "observed",
    "llm_calls": "observed", "llm_tokens": "observed", "llm_cost": "estimate",
    "llm_latency": "observed", "time_to_consensus": "heuristic",
}
TOTAL_METRICS = ("posts", "replies", "endorsements", "reach", "llm_calls", "llm_tokens",
                 "llm_cost", "llm_latency")
# time_to_consensus is undefined for runs that never reach it, so it cannot be ranked or tested.
COMPARABLE_METRICS = tuple(m for m in OUTCOME_METRICS if m != "time_to_consensus")


class LabError(Exception):
    """A client-safe error with an HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status
        self.public_message = message


@dataclass(frozen=True)
class LabSettings:
    db_path: str
    max_agents: int = 5000
    max_ticks: int = 500
    max_replicates: int = 30
    max_scenarios: int = 50
    max_concurrent_runs: int = 2
    max_queued_runs: int = 500
    checkpoint_every: int = 5
    max_wall_seconds: float = 3600.0
    max_events: int = 5_000_000
    max_llm_calls: int = 1000
    max_tokens: int = 1_000_000
    max_cost: float | None = None


def new_id(kind: str) -> str:
    return PREFIXES[kind] + uuid.uuid4().hex[:12]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def stamp(kind: str) -> dict:
    time = now()
    return {"id": new_id(kind), "created_at": time, "updated_at": time,
            "schema_version": SCHEMA_VERSION}


# ---------------------------------------------------------------- schema helpers

def text(max_length: int, min_length: int = 0) -> dict:
    return {"type": "string", "minLength": min_length, "maxLength": max_length}


def integer(low: int, high: int) -> dict:
    return {"type": "integer", "minimum": low, "maximum": high}


def number(low: float, high: float) -> dict:
    return {"type": "number", "minimum": low, "maximum": high}


def array(items: dict, max_items: int, min_items: int = 0) -> dict:
    return {"type": "array", "items": items, "maxItems": max_items, "minItems": min_items}


def obj(properties: dict, required: tuple = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def _finite(value, depth: int = 0) -> bool:
    if depth > 8:
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, int):
        return abs(value) <= 2**63
    if isinstance(value, dict):
        return all(_finite(v, depth + 1) for v in value.values())
    if isinstance(value, list):
        return all(_finite(v, depth + 1) for v in value)
    return True


def _encodable(value, depth: int = 0) -> bool:
    """No lone surrogates: they cannot be stored or returned as UTF-8."""
    if isinstance(value, str):
        return not any("\ud800" <= c <= "\udfff" for c in value)
    if depth > 8:
        return True  # rejected by _finite
    if isinstance(value, dict):
        return all(_encodable(k) and _encodable(v, depth + 1) for k, v in value.items())
    if isinstance(value, list):
        return all(_encodable(v, depth + 1) for v in value)
    return True


def _oversized(value, schema: dict, label: str, depth: int = 0) -> str | None:
    """A precise message for the first integer too large for the generic check."""
    if type(value) is int and abs(value) > 2**63:
        low, high = schema.get("minimum", -2**63), schema.get("maximum", 2**63)
        return f"{label}: integer out of range; allowed {low} to {high}"
    if depth <= 8 and isinstance(value, (dict, list)):
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, item in items:
            child = (schema.get("properties", {}).get(key, {}) if isinstance(value, dict)
                     else schema.get("items", {}))
            name = f"{label}.{str(key)[:60]}" if isinstance(value, dict) else f"{label}[{key}]"
            if found := _oversized(item, child, name, depth + 1):
                return found
    return None


def check(value, schema: dict, label: str = "body"):
    if message := _oversized(value, schema, label):
        raise LabError(message)
    if not _finite(value):
        raise LabError(f"{label}: numbers must be finite and structures shallow")
    if not _encodable(value):
        raise LabError(f"{label}: text must be valid Unicode")
    errors = validate_schema(value, schema, label)
    if errors:
        raise LabError("; ".join(errors[:3]))
    return value


# ---------------------------------------------------------------- entity schemas

WORKSPACE = obj({"name": text(120, 1), "description": text(2000)}, ("name",))

PARAMETER_BOUNDS = {
    "activation.diurnal_amplitude": (0, 1), "activation.peak_hour": (0, 24),
    "feed.size": (0, 50), "feed.window": (1, 1000), "feed.half_life": (0.1, 1000),
    "feed.w_recency": (0, 10), "feed.w_influence": (0, 10), "feed.w_homophily": (0, 10),
    "influence.mu": (0, 1), "influence.eps_min": (0, 2), "influence.eps_max": (0, 2),
    "influence.repulsion": None, "influence.rejection_threshold": (0, 2),
    "influence.mu_repulsion": (0, 1),
    "behavior.base_post": (0, 1), "behavior.base_reply": (0, 1),
    "behavior.base_endorse": (0, 1), "behavior.stance_noise": (0, 1),
}


def parameter_type(key: str) -> str:
    """"boolean", "integer" or "number", as the engine's default for the key."""
    section, name = key.split(".")
    kind = type(DEFAULT_CONFIG[section][name])
    return "boolean" if kind is bool else "integer" if kind is int else "number"


def parameters(value, label: str = "parameters") -> dict:
    """Engine configuration overrides as a flat ``{dotted.key: value}`` mapping.

    Ticks, the clock and metric definitions are controlled variables and cannot
    differ between scenarios."""
    if not isinstance(value, dict):
        raise LabError(f"{label} must be an object")
    flat = {}
    for key, item in value.items():
        if isinstance(item, dict):
            flat.update({f"{key}.{inner}": v for inner, v in item.items()})
        else:
            flat[key] = item
    for key, item in flat.items():
        if key not in PARAMETER_BOUNDS:
            raise LabError(f"{label}: unknown or controlled parameter {key[:60]!r}")
        bounds = PARAMETER_BOUNDS[key]
        section, name = key.split(".")
        if bounds is None:
            if type(item) is not bool:
                raise LabError(f"{label}.{key} must be a boolean")
            continue
        check(item, number(*bounds), f"{label}.{key}")
        if parameter_type(key) == "integer":
            if type(item) is not int:
                raise LabError(f"{label}.{key} must be an integer")
        else:
            flat[key] = float(item)
    return flat


def parameter_value(config: dict, key: str):
    section, name = key.split(".")
    return config[section][name]


def experiment_schema(s: LabSettings) -> dict:
    return obj({
        "workspace_id": text(32), "template": {"type": ["string", "null"], "maxLength": 40},
        "title": text(200, 1), "research_question": text(2000, 1),
        "decision_objective": text(2000, 1), "base_seed": integer(0, 2**31),
        "replicates": integer(1, s.max_replicates),
        "config": obj({"ticks": integer(1, s.max_ticks), "topic": text(200, 1),
                       "parameters": {"type": "object"}}),
        "budget": obj({"max_wall_seconds": number(1, s.max_wall_seconds),
                       "max_events": integer(100, s.max_events),
                       "max_llm_calls": integer(0, s.max_llm_calls),
                       "max_tokens": integer(0, s.max_tokens),
                       "max_cost": number(0, 1_000_000)}),
        "objectives": objectives_schema(),
    })


def objectives_schema() -> dict:
    return array(obj({
        "metric": {"type": "string", "enum": list(COMPARABLE_METRICS)},
        "direction": {"type": "string", "enum": ["maximize", "minimize"]},
        "weight": number(0.000001, 1000),
        "threshold": {"type": ["number", "null"]},
    }, ("metric", "direction", "weight")), 10)


HYPOTHESIS = obj({
    "statement": text(1000, 1),
    "metric": {"type": "string", "enum": list(COMPARABLE_METRICS)},
    "direction": {"type": "string", "enum": ["increase", "decrease"]},
    "scenario_id": {"type": ["string", "null"], "maxLength": 32},
    "min_effect": number(0, 1_000_000),
}, ("statement", "metric", "direction"))


# ---------------------------------------------------------------- population

_TRAIT_NAMES = ("openness", "conformity", "activity", "influence", "stubbornness")
_DISTRIBUTION_FIELDS = {
    "normal": {"mean": number(-10, 10), "std": number(0, 10)},
    "uniform": {"low": number(-1, 1), "high": number(-1, 1)},
    "beta": {"a": number(0.05, 100), "b": number(0.05, 100), "low": number(-1, 1),
             "high": number(-1, 1)},
    "fixed": {"value": number(-1, 1)},
}
MAX_DEGREE = 200


def _distribution(value, label: str) -> None:
    kind = value.get("type") if isinstance(value, dict) else None
    if not isinstance(kind, str) or kind not in _DISTRIBUTION_FIELDS:
        raise LabError(f"{label}.type must be one of {sorted(_DISTRIBUTION_FIELDS)}")
    check(value, obj({"type": {"type": "string"}, **_DISTRIBUTION_FIELDS[kind]},
                     ("type", "value") if kind == "fixed" else ("type",)), label)
    if value.get("low", -1) > value.get("high", 1):
        raise LabError(f"{label}: low must not exceed high")


def _demographics(value, label: str) -> None:
    if not isinstance(value, dict) or len(value) > 10:
        raise LabError(f"{label} must be an object with at most 10 keys")
    for key, weights in value.items():
        if len(key) > 40 or not isinstance(weights, dict) or not 1 <= len(weights) <= 30:
            raise LabError(f"{label}: each entry needs 1..30 weighted values")
        for name, weight in weights.items():
            if len(name) > 80:
                raise LabError(f"{label}: value names must be at most 80 characters")
            check(weight, number(0, 1_000_000), f"{label}.{key}")
        if sum(weights.values()) <= 0:
            raise LabError(f"{label}.{key}: weights must sum to more than zero")


def population_spec(value, s: LabSettings) -> dict:
    """Validate a population spec strictly and return the engine's normal form."""
    check(value, obj({
        "size": integer(1, s.max_agents),
        "groups": array(obj({
            "name": text(60, 1), "share": number(0, 1_000_000), "traits": {"type": "object"},
            "opinion": {"type": "object"}, "confidence": {"type": "object"},
            "demographics": {"type": "object"},
            "policy": {"type": "string", "enum": ["rule", "llm"]},
        }, ("name",)), 20),
        "demographics": {"type": "object"},
        "network": {"type": "object"},
    }, ("size",)), "spec")
    _demographics(value.get("demographics", {}), "spec.demographics")
    for i, group in enumerate(value.get("groups", [])):
        label = f"spec.groups[{i}]"
        for trait, dist in group.get("traits", {}).items():
            if trait not in _TRAIT_NAMES:
                raise LabError(f"{label}.traits: unknown trait")
            _distribution(dist, f"{label}.traits.{trait}")
        for field in ("opinion", "confidence"):
            if field in group:
                _distribution(group[field], f"{label}.{field}")
        _demographics(group.get("demographics", {}), f"{label}.demographics")
    size = value["size"]
    network = value.get("network", {"type": "small_world"})
    degree = number(0, MAX_DEGREE)
    probability = number(0, min(1.0, MAX_DEGREE / max(size - 1, 1)))
    fields = {
        "random": {"p": probability, "avg_degree": degree},
        "small_world": {"k": integer(0, MAX_DEGREE), "beta": number(0, 1)},
        "scale_free": {"m": integer(1, 50), "reciprocity": number(0, 1)},
        "groups": {"p_in": probability, "p_out": probability},
    }
    kind = network.get("type", "small_world")
    if not isinstance(kind, str) or kind not in fields:
        raise LabError(f"spec.network.type must be one of {sorted(fields)}")
    check(network, obj({"type": {"type": "string"}, **fields[kind]}), "spec.network")
    try:
        return PopulationSpec(**value).to_dict()
    except (ValueError, TypeError) as exc:
        raise LabError(f"invalid population spec: {exc}") from None


# ---------------------------------------------------------------- scenarios

SCENARIO = obj({"name": text(120, 1), "description": text(2000), "baseline": {"type": "boolean"},
                "parameters": {"type": "object"},
                "interventions": array({"type": "object"}, 100)}, ("name",))


def intervention(value) -> dict:
    """Strict form of the engine's intervention spec (engine field names plus types and bounds)."""
    shared = {
        "type": {"type": "string"}, "tick": integer(0, 1_000_000),
        "target": obj({"group": text(60, 1), "fraction": number(0, 1),
                       "ids": array(text(12, 2), 10_000)}),
    }
    edges = array(array(text(12, 2), 2, 2), 1000)
    specific = {
        "shift_opinion": {"delta": number(-2, 2), "toward": number(-1, 1), "amount": number(0, 1)},
        "set_activity": {"value": number(0, 1), "multiplier": number(0, 100)},
        "inject_post": {"stance": number(-1, 1), "text": text(1000), "influence": number(0, 1),
                        "tie": number(0, 1), "boost": number(0, 100)},
        "add_edges": {"edges": edges, "followee": text(12, 2)},
        "remove_edges": {"edges": edges, "followee": text(12, 2)},
        "exposure_boost": {"boost": number(0, 100), "stance": number(-1, 1),
                           "tolerance": number(0, 2), "duration": integer(1, 1_000_000),
                           "extra_slots": integer(0, 50)},
    }
    kind = value.get("type") if isinstance(value, dict) else None
    if not isinstance(kind, str) or kind not in specific:
        raise LabError(f"intervention type must be one of {sorted(specific)}")
    check(value, obj({**shared, **specific[kind]}, ("type", "tick")), "intervention")
    try:
        return validate_engine_intervention(value)
    except ValueError as exc:
        raise LabError(str(exc)) from None


def run_config(experiment: dict, scenario_parameters: dict) -> dict:
    """The engine configuration of one scenario."""
    config = experiment["config"]
    base = make_config({"ticks": config["ticks"], "topic": config["topic"]})
    merged = make_config(config.get("parameters", {}), base=base)
    return make_config(scenario_parameters, base=merged)
