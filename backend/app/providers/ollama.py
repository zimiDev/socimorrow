"""Local Ollama through its OpenAI-compatible endpoint, with a capability probe."""

from __future__ import annotations

from typing import Iterable, Optional

import httpx

from .base import Capabilities
from .openai_compatible import OpenAICompatibleProvider

DEFAULT_BASE_URL = "http://localhost:11434/v1"
PROBE_TIMEOUT = 2.0


class OllamaProvider(OpenAICompatibleProvider):
    name = "ollama"
    requires_key = False

    def __init__(self, model: str, *, base_url: str = DEFAULT_BASE_URL,
                 allowed_hosts: Optional[Iterable[str]] = None,
                 transport: Optional[httpx.BaseTransport] = None, **kwargs):
        base_url = base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        kwargs.pop("api_key", None)
        super().__init__(model, base_url=base_url, allowed_hosts=allowed_hosts,
                         transport=transport, **kwargs)
        self._probe_client = httpx.Client(transport=transport, timeout=PROBE_TIMEOUT)
        self._probed: Optional[Capabilities] = None

    @property
    def _root(self) -> str:
        return self.base_url[: -len("/v1")]

    def list_models(self) -> Optional[list[str]]:
        """Installed model names from ``/api/tags``; None if Ollama is unreachable."""

        try:
            response = self._probe_client.get(f"{self._root}/api/tags")
            response.raise_for_status()
            return [str(m["name"]) for m in response.json()["models"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None

    def capabilities(self) -> Capabilities:
        if self._probed:
            return self._probed
        fallback = Capabilities(json_mode=self._json_mode, streaming=True)
        try:
            response = self._probe_client.post(f"{self._root}/api/show", json={"model": self.model})
            response.raise_for_status()
            body = response.json()
            reported = body.get("capabilities")
            context = next((v for k, v in (body.get("model_info") or {}).items()
                            if k.endswith(".context_length") and type(v) is int), None)
        except (httpx.HTTPError, ValueError, AttributeError):
            return fallback
        self._probed = Capabilities(
            json_mode=self._json_mode,
            tool_use="tools" in reported if isinstance(reported, list) else None,
            vision="vision" in reported if isinstance(reported, list) else None,
            max_context=context, streaming=True)
        return self._probed
