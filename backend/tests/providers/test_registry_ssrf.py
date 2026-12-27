import json

import httpx
import pytest

from app.providers import (AuthError, ProviderError, UnsafeURL, build_provider, describe,
                           test_connection as check_connection, validate_base_url)
from app.providers import ssrf

KEY = "sk-REGISTRY-SECRET"


@pytest.mark.parametrize("env,name", [
    ({}, "offline"),
    ({"LLM_API_KEY": KEY}, "offline"),  # a key alone never selects a paid provider
    ({"SOCIMORROW_PROVIDER": "openai", "LLM_API_KEY": KEY}, "openai"),
    ({"SOCIMORROW_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": KEY}, "anthropic"),
    ({"SOCIMORROW_PROVIDER": "gemini", "GEMINI_API_KEY": KEY, "LLM_MODEL_NAME": "g"}, "gemini"),
    ({"SOCIMORROW_PROVIDER": "ollama", "LLM_MODEL_NAME": "llama"}, "ollama"),
    ({"SOCIMORROW_PROVIDER": "offline", "LLM_API_KEY": KEY}, "offline"),
])
def test_selection(env, name):
    assert build_provider(env=env).name == name


def test_defaults_and_errors():
    assert build_provider(env={"SOCIMORROW_PROVIDER": "openai", "LLM_API_KEY": KEY}).model == "gpt-4o-mini"
    assert build_provider(env={"SOCIMORROW_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": KEY}).model == "claude-opus-5-6"
    with pytest.raises(AuthError):
        build_provider({"provider": "openai"}, env={})
    with pytest.raises(ProviderError, match="no model"):
        build_provider({"provider": "ollama"}, env={})
    with pytest.raises(ProviderError, match="unknown provider"):
        build_provider({"provider": "nope"}, env={})
    # LLM_MODEL_NAME is not carried over to a different provider chosen by config.
    env = {"LLM_API_KEY": KEY, "LLM_MODEL_NAME": "openai-model", "ANTHROPIC_API_KEY": KEY}
    assert build_provider({"provider": "anthropic"}, env=env).model == "claude-opus-5-6"


def test_server_key_is_not_sent_to_a_config_supplied_url():
    env = {"LLM_API_KEY": KEY, "ANTHROPIC_API_KEY": KEY}
    for name in ("openai", "anthropic"):
        with pytest.raises(AuthError):
            build_provider({"provider": name, "base_url": "https://evil.example/v1"}, env=env)
    seen = []

    def handle(request):
        seen.append(request.headers["authorization"])
        return httpx.Response(401, json={})

    check_connection({"provider": "openai", "base_url": "https://other.example/v1", "api_key": "own-key"}, env=env,
                     transport=httpx.MockTransport(handle))
    assert seen == ["Bearer own-key"]


@pytest.mark.parametrize("env", [
    {}, {"SOCIMORROW_PROVIDER": "openai", "LLM_API_KEY": KEY, "LLM_BASE_URL": f"https://proxy.example/{KEY}/v1"},
    {"SOCIMORROW_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": KEY},
    {"SOCIMORROW_PROVIDER": "gemini", "GEMINI_API_KEY": KEY, "LLM_MODEL_NAME": "g"},
])
def test_describe_has_no_secret(env):
    info = describe(build_provider(env=env))
    assert KEY not in json.dumps(info)
    assert set(info) == {"provider", "model", "base_url_host", "has_key", "capabilities"}
    assert info["has_key"] is bool(env)


def test_check_connection_reports_config_errors():
    result = check_connection({"provider": "openai"}, env={})
    assert not result["ok"] and result["error"] == "AuthError"
    assert check_connection(env={})["ok"]


@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1", "https://example.com:8443/v1/", "http://localhost:11434/v1",
    "http://127.0.0.1:8000", "http://[::1]:8000/v1", "https://10.0.0.5/v1",
])
def test_allowed_urls(url):
    assert validate_base_url(url, ()) == url.rstrip("/")


@pytest.mark.parametrize("url", [
    "http://example.com/v1", "http://10.0.0.5/v1", "ftp://example.com", "file:///etc/passwd",
    "gopher://localhost", "", "example.com/v1",
    "https://169.254.169.254/latest", "http://169.254.169.254", "https://[fe80::1]/",
    "https://[fd00:ec2::254]/", "https://[::ffff:169.254.169.254]/", "https://2852039166/",
    "https://0xa9fea9fe/", "https://0.0.0.0/", "https://metadata.google.internal./",
    "https://user:pw@example.com/", "https://example.com/?a=1", "https://example.com\\@evil/",
    "https://%31%36%39.254.169.254/", "https://example.com:99999/",
])
def test_blocked_urls(url):
    with pytest.raises(UnsafeURL):
        validate_base_url(url, ())


def test_allowlist_permits_http_but_never_metadata():
    env = {"PROVIDER_ALLOWED_HOSTS": "ollama, host.docker.internal, 169.254.169.254"}
    allowed = ssrf.allowed_hosts_from_env(env)
    assert validate_base_url("http://ollama:11434/v1", allowed)
    with pytest.raises(UnsafeURL):
        validate_base_url("http://169.254.169.254/", allowed)
    provider = build_provider(
        {"provider": "ollama", "model": "m"},
        env={**env, "OLLAMA_BASE_URL": "http://host.docker.internal:11434"})
    assert provider.base_url == "http://host.docker.internal:11434/v1"


def test_name_resolving_to_metadata_is_blocked(monkeypatch):
    monkeypatch.setattr(ssrf, "_resolve", lambda host: ["169.254.169.254"])
    with pytest.raises(UnsafeURL):
        validate_base_url("https://innocent.example/v1", ())
