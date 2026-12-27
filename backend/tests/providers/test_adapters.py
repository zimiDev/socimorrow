import json

import httpx
import pytest

from app.providers import (AuthError, InvalidResponse, Message, ProviderError, ProviderTimeout,
                           RateLimited, RetryPolicy, UsageLedger)
from app.providers.anthropic import AnthropicProvider
from app.providers.gemini import GeminiProvider
from app.providers.ollama import OllamaProvider
from app.providers.openai_compatible import OpenAICompatibleProvider

KEY = "sk-test-SECRET-123"
MESSAGES = [Message("system", "Be brief."), Message("user", "Hi")]


def openai_body(text="hello", finish="stop"):
    return {"id": "x", "object": "chat.completion", "created": 0, "model": "m-1",
            "choices": [{"index": 0, "finish_reason": finish,
                         "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}


def anthropic_body(text="hello", stop="end_turn"):
    return {"model": "claude-x", "stop_reason": stop,
            "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
            "usage": {"input_tokens": 5, "output_tokens": 3, "cache_read_input_tokens": 2}}


class Server:
    """Replays responses (or raises exceptions) and keeps the requests."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        self.requests.append(request)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def body(self, index=0):
        return json.loads(self.requests[index].content)


def make(cls, server, **kwargs):
    kwargs.setdefault("retry", RetryPolicy(max_attempts=1))
    if cls is not OllamaProvider:
        kwargs.setdefault("api_key", KEY)
    model = kwargs.pop("model", "m-1")
    return cls(model, transport=server.transport, **kwargs)


@pytest.mark.parametrize("cls,url,auth", [
    (OpenAICompatibleProvider, "https://api.openai.com/v1/chat/completions", f"Bearer {KEY}"),
    (GeminiProvider,
     "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", f"Bearer {KEY}"),
    (OllamaProvider, "http://localhost:11434/v1/chat/completions", "Bearer not-needed"),
])
def test_openai_shaped_request_and_usage(cls, url, auth):
    server = Server(httpx.Response(200, json=openai_body()))
    result = make(cls, server).complete(MESSAGES, max_tokens=50, temperature=0.2)
    request = server.requests[0]
    assert str(request.url) == url
    assert request.headers["authorization"] == auth
    assert server.body() == {"model": "m-1", "max_tokens": 50, "temperature": 0.2, "messages": [
        {"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}]}
    assert result.text == "hello" and result.data is None
    assert result.usage == {"prompt_tokens": 11, "completion_tokens": 7}
    assert (result.provider, result.model, result.raw_finish_reason) == (cls.name, "m-1", "stop")


def test_json_mode_is_sent_and_dropped_when_rejected():
    rejected = httpx.Response(400, json={"error": {"param": "response_format", "message": "no"}})
    server = Server(rejected, httpx.Response(200, json=openai_body('{"a": 1}')))
    provider = make(OpenAICompatibleProvider, server)
    result = provider.complete(MESSAGES, schema={"type": "object"})
    assert result.data == {"a": 1}
    assert server.body(0)["response_format"] == {"type": "json_object"}
    assert "response_format" not in server.body(1)
    assert provider.capabilities().json_mode is False


def test_anthropic_request_shape_and_usage():
    server = Server(httpx.Response(200, json=anthropic_body()))
    result = make(AnthropicProvider, server, model="claude-haiku-4-5").complete(
        MESSAGES, max_tokens=64, temperature=1.5)
    request = server.requests[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == KEY
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert server.body() == {"model": "claude-haiku-4-5", "max_tokens": 64, "system": "Be brief.",
                             "temperature": 1.0, "messages": [{"role": "user", "content": "Hi"}]}
    assert result.text == "hello"
    assert result.usage == {"prompt_tokens": 7, "completion_tokens": 3}
    assert result.raw_finish_reason == "end_turn"


def test_anthropic_omits_temperature_for_models_that_reject_it():
    server = Server(httpx.Response(200, json=anthropic_body()))
    make(AnthropicProvider, server, model="claude-opus-5-6").complete(MESSAGES, temperature=0.5)
    assert "temperature" not in server.body()


def test_anthropic_refusal():
    server = Server(httpx.Response(200, json=anthropic_body(stop="refusal")))
    with pytest.raises(InvalidResponse):
        make(AnthropicProvider, server).complete(MESSAGES)


ALL = [OpenAICompatibleProvider, AnthropicProvider, GeminiProvider, OllamaProvider]


@pytest.mark.parametrize("cls", ALL)
@pytest.mark.parametrize("reply,error", [
    (httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}}), AuthError),
    (httpx.Response(429, headers={"Retry-After": "7"}, json={}), RateLimited),
    (httpx.Response(500, json={"error": KEY}), ProviderError),
    (httpx.ReadTimeout("slow"), ProviderTimeout),
    (httpx.ConnectError("down"), ProviderError),
    (httpx.Response(302, headers={"Location": "http://169.254.169.254/"}), ProviderError),
    (httpx.Response(200, text="<html>"), InvalidResponse),
])
def test_error_mapping_never_leaks_key(cls, reply, error):
    server, ledger = Server(reply), UsageLedger()
    with pytest.raises(error) as caught:
        make(cls, server, ledger=ledger).complete(MESSAGES)
    assert KEY not in str(caught.value) and KEY not in repr(caught.value)
    assert caught.value.__suppress_context__ or caught.value.__context__ is None
    if error is RateLimited:
        assert caught.value.retry_after == 7
    assert len(server.requests) == 1
    assert ledger.records()[0]["ok"] is False


@pytest.mark.parametrize("cls", ALL)
def test_retries_are_not_stacked_with_sdk(cls):
    server = Server(httpx.Response(500, json={}))
    sleeps = []
    with pytest.raises(ProviderError):
        make(cls, server, retry=RetryPolicy(max_attempts=3, sleep=sleeps.append)).complete(MESSAGES)
    assert len(server.requests) == 3 and len(sleeps) == 2


def test_bad_key_characters_rejected_without_echo():
    with pytest.raises(AuthError) as caught:
        AnthropicProvider(api_key="sk-\u00e9-secret")
    assert "secret" not in str(caught.value)


def test_ollama_probe():
    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m-1"}]})
        assert request.url.path == "/api/show"
        return httpx.Response(200, json={"capabilities": ["completion", "tools"],
                                         "model_info": {"llama.context_length": 8192}})

    provider = OllamaProvider("m-1", base_url="http://localhost:11434",
                              transport=httpx.MockTransport(handle))
    capabilities = provider.capabilities()
    assert (capabilities.tool_use, capabilities.vision, capabilities.max_context) == (True, False, 8192)
    assert provider.list_models() == ["m-1"]


def test_ollama_probe_unreachable():
    server = Server(httpx.ConnectError("down"))
    provider = make(OllamaProvider, server)
    assert provider.capabilities().max_context is None
    assert provider.capabilities().tool_use is None
    assert provider.list_models() is None


def test_connection_check():
    ok = make(AnthropicProvider, Server(httpx.Response(200, json=anthropic_body()))).test_connection()
    bad = make(AnthropicProvider, Server(httpx.Response(401, json={}))).test_connection()
    assert ok["ok"] and ok["latency_s"] is not None
    assert not bad["ok"] and bad["error"] == "AuthError" and KEY not in json.dumps(bad)
