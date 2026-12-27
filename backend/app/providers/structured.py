"""JSON extraction, a JSON-schema subset validator and repair-once."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

MAX_ERRORS = 10

_FENCE = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\n(.*?)```", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_MISSING = object()


def _reject_constant(_name):
    raise ValueError("NaN and Infinity are not JSON")


def _loads(text: str) -> Any:
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return _MISSING


def _balanced_end(text: str, start: int) -> Optional[int]:
    """Index after the bracket closing ``text[start]``; None if never closed."""

    depth, in_string, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
            if depth == 0:
                return index + 1
    return None


def extract_json(text: str, expected: Optional[str] = None) -> Any:
    """Parse JSON from model text. Raises ValueError; never repairs truncated JSON."""

    cleaned = _THINK.sub("", text or "").strip().lstrip("\ufeff")
    for candidate in [cleaned, *(m.group(1).strip() for m in _FENCE.finditer(cleaned))]:
        value = _loads(candidate)
        scalar_wanted = expected not in (None, "object", "array")
        if value is not _MISSING and (scalar_wanted or isinstance(value, (dict, list))):
            return value
    openers = {"object": "{", "array": "["}.get(expected, "{[")
    position = 0
    while True:
        starts = [i for i in (cleaned.find(c, position) for c in openers) if i >= 0]
        if not starts:
            break
        start = min(starts)
        end = _balanced_end(cleaned, start)
        if end is None:
            break  # truncated: do not return a nested fragment
        value = _loads(cleaned[start:end])
        if value is not _MISSING:
            return value
        position = end
    raise ValueError("no complete JSON value found")


_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate(value: Any, schema: dict, path: str = "$") -> list[str]:
    """Errors for the supported keywords; other keywords are ignored."""

    errors: list[str] = []
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else list(kinds)
        if not any(_TYPES.get(kind, lambda _: False)(value) for kind in kinds):
            return [f"{path}: expected {' or '.join(kinds)}"]
    if "enum" in schema and not any(
        value == option and isinstance(value, bool) == isinstance(option, bool)
        for option in schema["enum"]
    ):
        errors.append(f"{path}: must be one of {json.dumps(schema['enum'])}")
    if _TYPES["number"](value):
        low, high = schema.get("minimum", schema.get("min")), schema.get("maximum", schema.get("max"))
        if low is not None and value < low:
            errors.append(f"{path}: must be >= {low}")
        if high is not None and value > high:
            errors.append(f"{path}: must be <= {high}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        errors += [f"{path}.{key}: required" for key in schema.get("required", ()) if key not in value]
        for key, item in value.items():
            if key in properties:
                errors += validate(item, properties[key], f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{key}: not allowed")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than {schema['maxItems']} items")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                errors += validate(item, schema["items"], f"{path}[{index}]")
    return errors[:MAX_ERRORS]


def parse_and_validate(text: str, schema: dict) -> tuple[Any, list[str]]:
    expected = schema.get("type") if isinstance(schema.get("type"), str) else None
    try:
        value = extract_json(text, expected)
    except ValueError as error:
        return None, [str(error)]
    return value, validate(value, schema)


def instruction(schema: dict) -> str:
    return ("Reply with only a JSON value (no prose, no code fence) that matches this JSON Schema:\n"
            + json.dumps(schema, ensure_ascii=False, sort_keys=True))


def repair_prompt(errors: list[str]) -> str:
    return ("Your previous reply was not valid. Problems:\n- " + "\n- ".join(errors)
            + "\nReply again with only the corrected JSON.")
