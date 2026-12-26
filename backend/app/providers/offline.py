"""Deterministic rule-based provider. No model, no network, zero cost.

Output is a heuristic placeholder shaped like the requested schema, not an
analysis. The same seed, messages and schema give the same output.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from typing import Any, Optional

from .base import BaseProvider, Capabilities, RawReply

LABEL = "[offline heuristic]"
_POSITIVE = frozenset("good great support benefit improve gain agree like love win help safe "
                      "positive opportunity growth favor".split())
_NEGATIVE = frozenset("bad poor oppose harm cost lose risk disagree hate fail unsafe negative "
                      "threat decline against".split())
_SCORE_KEYS = ("stance", "opinion", "sentiment")


def _lean(text: str) -> float:
    words = re.findall(r"[a-z]+", text.lower())
    pos = sum(w in _POSITIVE for w in words)
    neg = sum(w in _NEGATIVE for w in words)
    return (pos - neg) / (pos + neg) if pos + neg else 0.0


def _generate(schema: dict, key: str, rng: random.Random, lean: float) -> Any:
    def pick(options):
        return options[int(rng.random() * len(options))]

    if schema.get("enum"):
        return pick(schema["enum"])
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "null")
    if kind is None:
        kind = "object" if "properties" in schema else "string"
    name = key.lower()
    if kind == "object":
        properties = schema.get("properties", {})
        keys = list(dict.fromkeys([*properties, *schema.get("required", ())]))
        return {k: _generate(properties.get(k, {}), k, rng, lean) for k in keys}
    if kind == "array":
        low = schema.get("minItems", 0)
        count = max(low, min(1, schema.get("maxItems", 1)))
        return [_generate(schema.get("items", {}), key, rng, lean) for _ in range(count)]
    if kind in ("number", "integer"):
        signed = any(word in name for word in _SCORE_KEYS)
        low = schema.get("minimum", schema.get("min"))
        high = schema.get("maximum", schema.get("max"))
        if low is None:
            low = -1 if signed else 0
            if high is not None and high < low:
                low = high - 1
        if high is None:
            high = max(low + 1, 1)
        if kind == "integer":
            first, last = -int(-low // 1), int(high // 1)
            return first + int(rng.random() * max(1, last - first + 1))
        if signed:
            value = 0.6 * lean + 0.4 * (2 * rng.random() - 1)
        else:
            value = low + rng.random() * (high - low)
        return round(min(max(value, low), high), 4) if low <= high else low
    if kind == "boolean":
        return rng.random() < 0.5 + 0.4 * lean
    if kind == "null":
        return None
    tone = "supportive" if lean > 0.2 else "critical" if lean < -0.2 else "neutral"
    text = f"{LABEL} {tone} placeholder for {name or 'reply'}"
    text = text.ljust(schema.get("minLength", 0), ".")
    return text[: schema.get("maxLength", len(text))]


class OfflineProvider(BaseProvider):
    name = "offline"

    def __init__(self, model: str = "rules-v1", *, seed: int = 0, **kwargs):
        super().__init__(model, **kwargs)
        self.seed = seed

    def capabilities(self) -> Capabilities:
        return Capabilities(json_mode=True, tool_use=False, vision=False, streaming=False)

    def _cost(self, tokens_in: Optional[int], tokens_out: Optional[int]) -> float:
        return 0.0

    def _send(self, messages, *, schema, max_tokens, temperature, timeout) -> RawReply:
        # The repair/instruction turns are excluded so they do not change the answer.
        user = [m.content for m in messages if m.role == "user"]
        material = json.dumps(
            [self.seed, [[m.role, m.content] for m in messages], schema], sort_keys=True)
        rng = random.Random(int.from_bytes(hashlib.sha256(material.encode()).digest()[:8], "big"))
        lean = _lean(user[0] if user else "")
        if schema is None:
            text = _generate({"type": "string"}, "reply", rng, lean)
        else:
            text = json.dumps(_generate(schema, "", rng, lean), sort_keys=True)
        return RawReply(text=text, prompt_tokens=0, completion_tokens=0, finish_reason="stop")
