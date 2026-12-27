"""Build a provider from a config dict and the environment.

Server-held keys from the environment are only sent to the base URL the
environment (or the provider default) names. A config that sets its own
``base_url`` must bring its own ``api_key``.
"""

from __future__ import annotations

import os
from typing import Mapping, Optional
from urllib.parse import urlsplit

from . import anthropic, gemini, ollama, openai_compatible
from .anthropic import AnthropicProvider
from .base import DEFAULT_TIMEOUT, BaseProvider
from .budget import ConcurrencyLimiter
from .errors import ProviderError
from .gemini import GeminiProvider
from .offline import OfflineProvider
from .ollama import OllamaProvider
from .openai_compatible import OpenAICompatibleProvider
from .pricing import PriceTable
from .retry import RetryPolicy
from .ssrf import allowed_hosts_from_env

PROVIDERS = ("openai", "anthropic", "gemini", "ollama", "offline")

# name: (class, key env var, base URL env var, default base URL, default model)
_SPECS = {
    "openai": (OpenAICompatibleProvider, "LLM_API_KEY", "LLM_BASE_URL",
               openai_compatible.DEFAULT_BASE_URL, "gpt-4o-mini"),
    "anthropic": (AnthropicProvider, "ANTHROPIC_API_KEY", None,
                  anthropic.DEFAULT_BASE_URL, anthropic.DEFAULT_MODEL),
    "gemini": (GeminiProvider, "GEMINI_API_KEY", None, gemini.DEFAULT_BASE_URL, ""),
    "ollama": (OllamaProvider, None, "OLLAMA_BASE_URL", ollama.DEFAULT_BASE_URL, ""),
}


def _provider_name(config: Mapping, env: Mapping[str, str]) -> str:
    name = str(config.get("provider") or env.get("SOCIMORROW_PROVIDER") or "").strip().lower()
    if not name:
        # Paid providers are opt-in: a key in the environment alone never selects one.
        name = "offline"
    if name not in PROVIDERS:
        raise ProviderError(f"unknown provider {name!r}; expected one of {', '.join(PROVIDERS)}")
    return name


def build_provider(config: Optional[Mapping] = None, env: Optional[Mapping[str, str]] = None,
                   **runtime) -> BaseProvider:
    """``runtime`` passes ``budget``, ``ledger``, ``limiter``, ``retry`` or ``transport``."""

    config = dict(config or {})
    env = os.environ if env is None else env
    name = _provider_name(config, env)
    runtime.setdefault("retry", RetryPolicy(max_attempts=int(config.get("max_attempts", 3))))
    runtime.setdefault(
        "limiter", ConcurrencyLimiter(int(config.get("max_concurrency", 4))))
    runtime["timeout"] = float(config.get("timeout") or DEFAULT_TIMEOUT)

    if name == "offline":
        runtime.pop("transport", None)
        return OfflineProvider(seed=int(config.get("seed", 0)), **runtime)

    cls, key_var, url_var, default_url, default_model = _SPECS[name]
    # LLM_MODEL_NAME belongs to the provider selected by the environment.
    env_model = env.get("LLM_MODEL_NAME") if name == _provider_name({}, env) else None
    model = config.get("model") or env_model or default_model
    server_url = (url_var and env.get(url_var)) or default_url
    base_url = config.get("base_url") or server_url
    api_key = config.get("api_key") or ""
    if not api_key and key_var and base_url.rstrip("/") == server_url.rstrip("/"):
        api_key = env.get(key_var, "")
    runtime["prices"] = PriceTable.from_env(env, model or "", config.get("prices"))
    return cls(model, base_url=base_url, api_key=api_key,
               allowed_hosts=allowed_hosts_from_env(env), **runtime)


def describe(provider: BaseProvider) -> dict:
    """Metadata safe to return from an API: no key, no URL path."""

    host = urlsplit(provider.base_url).hostname if provider.base_url else None
    return {
        "provider": provider.name,
        "model": provider.model,
        "base_url_host": host,
        "has_key": provider.has_key,
        "capabilities": provider.capabilities().to_dict(),
    }


def test_connection(config: Optional[Mapping] = None, env: Optional[Mapping[str, str]] = None,
                    timeout: float = 10.0, **runtime) -> dict:
    try:
        provider = build_provider(config, env, **runtime)
    except ProviderError as error:
        return {"ok": False, "provider": error.provider or None, "model": None,
                "latency_s": None, "error": type(error).__name__, "message": str(error)}
    return provider.test_connection(timeout)
