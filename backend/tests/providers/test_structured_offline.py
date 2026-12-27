import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.providers import InvalidResponse, Message
from app.providers.base import BaseProvider, RawReply
from app.providers.offline import LABEL, OfflineProvider
from app.providers.structured import extract_json, validate

SCHEMA = {
    "type": "object",
    "required": ["action", "stance", "text"],
    "additionalProperties": False,
    "properties": {
        "action": {"type": "string", "enum": ["post", "reply", "ignore"]},
        "stance": {"type": "number", "minimum": -1, "maximum": 1},
        "text": {"type": "string", "maxLength": 80},
        "tags": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        "rank": {"type": "integer", "min": 3, "max": 5},
    },
}
ASK = [Message("user", "Do you support this? It brings great benefit and growth.")]


class Scripted(BaseProvider):
    name = "scripted"

    def __init__(self, *replies):
        super().__init__("m")
        self.replies, self.seen = list(replies), []

    def _send(self, messages, **params):
        self.seen.append(list(messages))
        return RawReply(self.replies.pop(0), 10, 4, "stop")


@pytest.mark.parametrize("text", [
    '{"a": 1}',
    'Sure:\n```json\n{"a": 1}\n```\nDone.',
    'The answer is {"a": 1}, hope that helps {not json}',
    'note {bad} then {"a": 1}',
    '<think>{"a": 2}</think>{"a": 1}',
])
def test_extract(text):
    assert extract_json(text, "object") == {"a": 1}


@pytest.mark.parametrize("text", ["", "no json", '{"a": {"b": 1}, "c":', '{"a": NaN}', "42"])
def test_extract_rejects(text):
    with pytest.raises(ValueError):
        extract_json(text, "object")


def test_validator():
    errors = validate({"action": "x", "stance": 2, "text": 1, "tags": [1], "extra": 0}, SCHEMA)
    joined = " | ".join(errors)
    for fragment in ("$.action", "<= 1", "$.text: expected string", "fewer than 2",
                     "$.tags[0]", "$.extra: not allowed"):
        assert fragment in joined
    assert validate({}, SCHEMA)[0] == "$.action: required"
    assert validate(True, {"type": "integer"}) and validate(True, {"enum": [1]})


def test_repair_once_succeeds_and_sums_usage():
    provider = Scripted('{"stance": 5}', '{"action": "post", "stance": 0.5, "text": "y"}')
    result = provider.complete(ASK, schema=SCHEMA)
    assert result.data["stance"] == 0.5
    assert result.usage == {"prompt_tokens": 20, "completion_tokens": 8}
    repair = provider.seen[1]
    assert repair[-2] == Message("assistant", '{"stance": 5}')
    assert "$.action: required" in repair[-1].content
    assert [m.role for m in provider.seen[0]] == ["system", "user"]


def test_repair_only_once():
    provider = Scripted("garbage", "still garbage", '{"action": "post"}')
    with pytest.raises(InvalidResponse):
        provider.complete(ASK, schema=SCHEMA)
    assert len(provider.seen) == 2


def test_offline_conforms_and_is_deterministic():
    first = OfflineProvider(seed=7).complete(ASK, schema=SCHEMA)
    again = OfflineProvider(seed=7).complete(ASK, schema=SCHEMA)
    assert first.data == again.data and first.text == again.text
    assert validate(first.data, SCHEMA) == []
    assert first.provider == "offline" and first.data["text"].startswith(LABEL)
    assert first.data["stance"] > 0
    others = {OfflineProvider(seed=s).complete(ASK, schema=SCHEMA).text for s in range(8)}
    assert len(others) > 1
    for seed in range(50):
        assert validate(OfflineProvider(seed=seed).complete(ASK, schema=SCHEMA).data, SCHEMA) == []


def test_offline_output_is_stable_across_processes():
    code = ("from app.providers.offline import OfflineProvider\n"
            "print(OfflineProvider(seed=1).complete([{'role': 'user', 'content': 'q'}]).text,"
            " OfflineProvider(seed=1).complete([{'role': 'user', 'content': 'q'}],"
            " schema={'type': 'integer', 'maximum': 1000000}).data)")
    outputs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              check=True, cwd=Path(__file__).parents[2],
                              env={**os.environ, "PYTHONHASHSEED": seed}).stdout
               for seed in ("1", "2")}
    assert len(outputs) == 1


def test_offline_free_text_and_cost():
    provider = OfflineProvider()
    result = provider.complete(ASK)
    assert result.text.startswith(LABEL)
    assert provider.ledger.records()[0]["cost"] == 0.0
