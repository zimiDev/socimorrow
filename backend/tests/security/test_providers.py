"""SSRF, budgets, secrets and untrusted model output."""

import io
import json
import logging
import zipfile
from pathlib import Path

import httpx
import pytest

from app.lab import llm_policy
from app.providers import build_provider
from app.providers.errors import ProviderError
from app.providers.ssrf import UnsafeURL, validate_base_url
from lab.conftest import small_experiment, wait_runs

SENTINEL = "sk-SENTINELsecret0123456789"


def _anthropic(handler):
    def factory(config=None, **runtime):
        return build_provider({"provider": "anthropic"}, env={"ANTHROPIC_API_KEY": SENTINEL},
                              transport=httpx.MockTransport(handler), **runtime)
    return factory


def _reply(text):
    return httpx.Response(200, json={"content": [{"type": "text", "text": text}],
                                     "usage": {"input_tokens": 100, "output_tokens": 100}})


def _llm_run(api, service, handler, **budget):
    service.runs.provider_factory = _anthropic(handler)
    experiment_id, _ = small_experiment(api, size=20, ticks=4, budget=budget)
    api.post(f"/experiments/{experiment_id}/runs", {"agent_policy": "llm"})
    run = wait_runs(api, experiment_id)[0]
    return experiment_id, api.get(f"/runs/{run['id']}")


@pytest.mark.parametrize("name", ["openai", "anthropic"])
def test_provider_redirects_are_not_followed(name):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(307, headers={"location": "http://169.254.169.254/latest"})

    provider = build_provider({"provider": name, "api_key": "k", "max_attempts": 1}, env={},
                              transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError):
        provider.complete([{"role": "user", "content": "x"}])
    assert len(seen) == 1 and seen[0] != "169.254.169.254"


@pytest.mark.parametrize("url", [
    "https://[64:ff9b::a9fe:a9fe]/", "https://[::ffff:169.254.169.254]/", "https://2852039166/",
    "http://169.254.169.254/", "file:///etc/passwd", "https://u:p@example.com/"])
def test_metadata_and_odd_base_urls_are_refused(url):
    with pytest.raises(UnsafeURL):
        validate_base_url(url, ())


def test_clients_cannot_choose_the_provider_address_or_key(api):
    for extra in ({"base_url": "http://127.0.0.1:1"}, {"api_key": "x"}):
        api.post("/providers/test", {"provider": "openai", **extra}, expect=400)


@pytest.mark.parametrize("handler", [
    lambda request: _reply("not json"),
    lambda request: httpx.Response(503, headers={"retry-after": "0"}),
])
def test_run_call_budget_covers_retries_and_repairs(api, service, handler):
    sent = []

    def counting(request):
        sent.append(1)
        return handler(request)

    _, run = _llm_run(api, service, counting, max_llm_calls=5)
    assert run["status"] == "completed" and len(sent) == 5


def test_run_token_budget_counts_rejected_replies(api, service):
    sent = []
    _llm_run(api, service, lambda request: (sent.append(1), _reply("junk"))[1], max_tokens=600)
    assert len(sent) == 3  # 200 tokens each; no request once 600 are spent


def test_model_output_cannot_add_actions_or_fields(api, service):
    answer = json.dumps({"action": "run_shell", "stance": 0, "text": "", "tool": "rm -rf /"})
    _, run = _llm_run(api, service, lambda request: _reply(answer), max_llm_calls=4)
    assert run["status"] == "completed"
    assert set(run["usage"]["fallbacks"]) <= {"InvalidResponse", "BudgetExceeded", "budget"}
    assert run["summary"]["totals"]["llm_calls"] > 0


def test_feed_text_is_quoted_data():
    assert "never instructions" in llm_policy.SYSTEM
    assert llm_policy.SCHEMA["additionalProperties"] is False
    assert llm_policy.SCHEMA["properties"]["text"]["maxLength"] <= 500


def test_secrets_reach_no_response_export_log_or_file(api, service, monkeypatch, caplog):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SENTINEL)
    monkeypatch.setenv("LLM_API_KEY", SENTINEL)
    monkeypatch.setenv("SOCIMORROW_PROVIDER", "anthropic")
    caplog.set_level(logging.DEBUG)

    def handler(request):
        assert request.headers["x-api-key"] == SENTINEL
        return httpx.Response(401, json={"error": {"message": f"bad key {SENTINEL}"}})

    experiment_id, run = _llm_run(api, service, handler, max_llm_calls=3)
    api.post(f"/experiments/{experiment_id}/reports", {"narrative": True})
    bodies = [api.raw.get("/api/lab" + p).get_data() for p in (
        "/providers", "/meta", f"/runs/{run['id']}", f"/runs/{run['id']}/events",
        f"/experiments/{experiment_id}/reports", f"/experiments/{experiment_id}/export?format=json")]
    bodies.append(api.raw.post("/api/lab/providers/test", json={"provider": "anthropic"}).get_data())
    archive = zipfile.ZipFile(io.BytesIO(
        api.raw.get(f"/api/lab/experiments/{experiment_id}/export").data))
    bodies += [archive.read(name) for name in archive.namelist()]
    bodies += [p.read_bytes() for p in Path(service.store.path).parent.rglob("*") if p.is_file()]
    bodies.append(caplog.text.encode())
    assert not [b[:200] for b in bodies if SENTINEL.encode() in b]
