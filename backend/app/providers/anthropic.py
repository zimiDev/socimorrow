"""Anthropic Messages API over httpx."""

from __future__ import annotations

from typing import Iterable, Optional

import httpx

from .base import BaseProvider, Capabilities, RawReply, check_api_key, token_count
from .errors import InvalidResponse, ProviderError, ProviderTimeout, error_for_status
from .ssrf import validate_base_url

DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_MODEL = "claude-opus-5-6"
API_VERSION = "2023-06-01"

# Newer models reject sampling parameters with HTTP 400, so temperature is sent
# only to families known to accept it.
_ACCEPTS_TEMPERATURE = (
    "claude-3", "claude-haiku-4-5", "claude-sonnet-4", "claude-opus-4-0", "claude-opus-4-1",
    "claude-opus-4-5", "claude-opus-4-6", "claude-opus-4-2025",
)
_CONTEXT = {"claude-haiku-4-5": 200_000, "claude-opus-5-6": 1_000_000,
            "claude-sonnet-5-6": 1_000_000, "claude-haiku-5-5": 1_000_000}


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(self, model: str = DEFAULT_MODEL, *, api_key: str = "",
                 base_url: str = DEFAULT_BASE_URL, allowed_hosts: Optional[Iterable[str]] = None,
                 transport: Optional[httpx.BaseTransport] = None, **kwargs):
        super().__init__(model, **kwargs)
        self.base_url = validate_base_url(base_url, allowed_hosts).removesuffix("/v1")
        self._api_key = check_api_key(api_key, self.name)
        self.has_key = True
        self._client = httpx.Client(transport=transport, follow_redirects=False)

    def capabilities(self) -> Capabilities:
        # json_mode is False: this adapter relies on prompt guidance plus validation.
        return Capabilities(json_mode=False, tool_use=True, vision=True,
                            max_context=_CONTEXT.get(self.model), streaming=True)

    def _send(self, messages, *, schema, max_tokens, temperature, timeout) -> RawReply:
        body: dict = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": [{"role": m.role, "content": m.content}
                         for m in messages if m.role != "system"],
        }
        if system := "\n\n".join(m.content for m in messages if m.role == "system"):
            body["system"] = system
        if temperature is not None and self.model.startswith(_ACCEPTS_TEMPERATURE):
            body["temperature"] = min(max(temperature, 0.0), 1.0)
        try:
            response = self._client.post(
                f"{self.base_url}/v1/messages", json=body, timeout=timeout,
                headers={"x-api-key": self._api_key, "anthropic-version": API_VERSION})
        except httpx.TimeoutException:
            raise ProviderTimeout("anthropic request timed out", provider=self.name) from None
        except httpx.HTTPError:
            raise ProviderError("could not connect to anthropic", provider=self.name) from None
        if response.status_code != 200:
            raise error_for_status(response.status_code, response.headers, self.name)
        try:
            payload = response.json()
            text = "".join(b["text"] for b in payload["content"] if b.get("type") == "text")
            usage = payload.get("usage") or {}
            stop_reason = payload.get("stop_reason")
            model = payload.get("model")
            prompt = token_count(usage.get("input_tokens"))
            if prompt is not None:
                prompt += sum(token_count(usage.get(k)) or 0 for k in
                              ("cache_creation_input_tokens", "cache_read_input_tokens"))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise InvalidResponse("unreadable response from anthropic",
                                  provider=self.name) from None
        if stop_reason == "refusal":
            raise InvalidResponse("anthropic model refused the request", provider=self.name)
        return RawReply(text=text, prompt_tokens=prompt,
                        completion_tokens=token_count(usage.get("output_tokens")),
                        finish_reason=stop_reason, model=model)
