"""Chat Completions through the OpenAI SDK with a configurable ``base_url``."""

from __future__ import annotations

from typing import Iterable, Optional
from urllib.parse import urlsplit

import httpx
import openai

from ..utils.openai_chat_compat import create_chat_completion, extract_chat_completion_text
from .base import BaseProvider, Capabilities, RawReply, check_api_key, token_count
from .errors import InvalidResponse, ProviderError, ProviderTimeout, error_for_status
from .ssrf import validate_base_url

DEFAULT_BASE_URL = "https://api.openai.com/v1"


def _rejects_response_format(error: openai.APIStatusError) -> bool:
    return error.status_code in (400, 422) and "response_format" in str(error.body)


class OpenAICompatibleProvider(BaseProvider):
    name = "openai"
    requires_key = True

    def __init__(self, model: str, *, api_key: str = "", base_url: str = DEFAULT_BASE_URL,
                 json_mode: bool = True, allowed_hosts: Optional[Iterable[str]] = None,
                 transport: Optional[httpx.BaseTransport] = None, **kwargs):
        super().__init__(model, **kwargs)
        self.base_url = validate_base_url(base_url, allowed_hosts)
        if self.requires_key or api_key:
            api_key = check_api_key(api_key, self.name)
        self.has_key = bool(api_key)
        self._json_mode = json_mode
        # Redirects are off so a validated host cannot bounce the request elsewhere.
        self._client = openai.OpenAI(
            api_key=api_key or "not-needed", base_url=self.base_url, max_retries=0,
            http_client=httpx.Client(transport=transport, follow_redirects=False))

    def capabilities(self) -> Capabilities:
        official = urlsplit(self.base_url).hostname == "api.openai.com"
        return Capabilities(json_mode=self._json_mode, tool_use=True if official else None,
                            streaming=True if official else None)

    def _send(self, messages, *, schema, max_tokens, temperature, timeout) -> RawReply:
        response_format = None
        if schema is not None and schema.get("type") == "object" and self._json_mode:
            response_format = {"type": "json_object"}
        request = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        client = self._client.with_options(timeout=timeout)
        try:
            try:
                response = create_chat_completion(client, response_format=response_format, **request)
            except openai.APIStatusError as error:
                if response_format is None or not _rejects_response_format(error):
                    raise
                self._json_mode = False  # prompt-only JSON guidance from now on
                response = create_chat_completion(client, **request)
        except openai.APITimeoutError:
            raise ProviderTimeout(f"{self.name} request timed out", provider=self.name) from None
        except openai.APIStatusError as error:
            raise error_for_status(error.status_code, error.response.headers, self.name) from None
        except openai.APIConnectionError:
            raise ProviderError(f"could not connect to {self.name}", provider=self.name) from None
        except (openai.OpenAIError, ValueError):
            raise InvalidResponse(f"unreadable response from {self.name}",
                                  provider=self.name) from None

        choices = getattr(response, "choices", None)
        if not choices:
            raise InvalidResponse(f"{self.name} returned no choices", provider=self.name)
        usage = getattr(response, "usage", None)
        return RawReply(
            text=extract_chat_completion_text(response),
            prompt_tokens=token_count(getattr(usage, "prompt_tokens", None)),
            completion_tokens=token_count(getattr(usage, "completion_tokens", None)),
            finish_reason=getattr(choices[0], "finish_reason", None),
            model=getattr(response, "model", None))
