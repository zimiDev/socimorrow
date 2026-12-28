# Intelligence providers

`backend/app/providers/` is the provider-agnostic layer from
[engine-spec §7](architecture/engine-spec.md). It is independent of the legacy
`LLMClient` in `app/utils/llm_client.py`.

```python
from app.providers import Budget, UsageLedger, build_provider, describe

provider = build_provider(budget=Budget(max_calls=200), ledger=UsageLedger())
result = provider.complete(
    [{"role": "user", "content": "..."}],
    schema={"type": "object", "required": ["stance"],
            "properties": {"stance": {"type": "number", "minimum": -1, "maximum": 1}}},
    max_tokens=1024, stage="agent_turn")
result.data, result.usage, describe(provider)
```

`acomplete` runs the same pipeline in a worker thread. Cancelling it does not
abort a request that was already sent.

Testing is mostly against mock transports. One small budgeted run sent 30 real requests through the OpenAI-compatible adapter to Gemini's
OpenAI-compatible endpoint (17 ok, 12 x 429, 1 x 503; see [benchmarks](benchmarks/results.md)). The
Anthropic and native Gemini adapters have not been tested against real servers. A [CPU Ollama smoke](https://github.com/zimiDev/socimorrow/actions/runs/52237724926) on 2026-12-28 used SmolLM2 135M Q4_0: two real completions, token usage reported and the third request refused by a two-call budget. This is not a structured-output, simulation-quality or production-scale benchmark.

## Configuration

`SOCIMORROW_PROVIDER` is `openai`, `anthropic`, `gemini`, `ollama` or `offline`.
If it is unset, `offline` is used, even when API keys are present: paid providers are
opt-in, so a key in `.env` (for example for the legacy pipeline) is never spent by accident.
An explicitly chosen provider with a missing key is an error, not a fallback.

| Provider | Key | Base URL | Model (`LLM_MODEL_NAME`) |
|---|---|---|---|
| `openai` (any compatible server) | `LLM_API_KEY` | `LLM_BASE_URL`, default `https://api.openai.com/v1` | default `gpt-4o-mini` |
| `anthropic` | `ANTHROPIC_API_KEY` | `https://api.anthropic.com` | default `claude-opus-5-6` |
| `gemini` | `GEMINI_API_KEY` | `https://generativelanguage.googleapis.com/v1beta/openai/` | required |
| `ollama` | none | `OLLAMA_BASE_URL`, default `http://localhost:11434/v1` | required |
| `offline` | none | none | `rules-v1` |

`build_provider(config)` also accepts `provider`, `model`, `base_url`,
`api_key`, `timeout` (seconds, default 60), `max_attempts` (3),
`max_concurrency` (4), `prices` and `seed` (offline). `LLM_MODEL_NAME` applies
only to the provider the environment selects.

The concurrency limit and ledger belong to one provider instance unless you pass
a shared `limiter` / `ledger`.

`test_connection()` sends one tiny request with no retries and a 10 s timeout.
It spends a few tokens on paid providers.

## Capabilities

`capabilities()` describes the provider and model. `None` means unknown.

| Provider | json_mode | tool_use | vision | max_context | streaming |
|---|---|---|---|---|---|
| `openai` (api.openai.com) | yes | yes | unknown | unknown | yes |
| `openai` (other host) | yes, until rejected | unknown | unknown | unknown | unknown |
| `anthropic` | no (prompt-guided) | yes | yes | listed models only | yes |
| `gemini` | yes | yes | yes | unknown | yes |
| `ollama` | yes | probed | probed | probed | yes |
| `offline` | yes | no | no | unknown | no |

This layer sends text messages only. It does not expose tool use, vision or
streaming, even where the provider supports them. The Gemini row and the
Anthropic context sizes are static values that were not verified against the
live APIs. Ollama's probed context length is the model's maximum, which can be
larger than the context the server actually allocates.

## Structured output

With `schema`, the prompt asks for JSON and the reply is validated locally.
JSON mode is also requested for object schemas where supported. Supported
keywords: `type`, `properties`, `required`, `additionalProperties: false`,
`enum`, `minimum`/`maximum` (or `min`/`max`), `minLength`, `maxLength`,
`items`, `minItems`, `maxItems`. **Other keywords are ignored.**

An invalid reply is re-asked once with the validation errors, then
`InvalidResponse` is raised. The repair counts as a second call. Truncated JSON
is never completed or partially accepted.

Anthropic models newer than the 4.6 generation reject `temperature`, so it is
sent only to older families.

## Retries, budgets, usage

- Retries: 408, 429, 5xx and timeouts only, exponential backoff with jitter.
  SDK retries are disabled. `Retry-After` is honoured; if it exceeds 30 s the
  error is raised instead. Connection failures are not retried. The timeout is
  per network operation, not a total deadline.
- Budget: `Budget(max_calls, max_tokens, max_cost)` or any object with
  `check_call()` and `charge(tokens_in, tokens_out, cost)`. Every attempt counts
  as a call. Token and cost limits can be overshot by calls already in flight.
  If a server reports no token usage, token limits cannot be enforced for it.
- Prices are never built in. Set `SOCIMORROW_PRICES` to
  `{"provider/model": {"input": 0.0, "output": 0.0}}` (USD or any one currency,
  per million tokens), or `LLM_PRICE_INPUT_PER_MTOK` and
  `LLM_PRICE_OUTPUT_PER_MTOK` for the current model. Without a price, cost is
  `None`, and a `max_cost` budget refuses further calls after the first one.
  Cache-read and cache-write tokens are priced as ordinary input tokens.
- `UsageLedger` records each attempt and aggregates totals, per stage, and
  p50/p95 latency. It is held in memory only.

## Determinism

| | Reproducible? |
|---|---|
| `offline`, same seed, messages and schema | yes, identical output |
| Backoff delays with `RetryPolicy(seed=...)` | yes |
| Any LLM provider, including local Ollama | **no** |

Offline output is a rule-based placeholder shaped like the schema, with a small
word-count sentiment lean. Its text is prefixed `[offline heuristic]`. It is not
a model judgement and should not be presented as one. It costs zero.

## Security

- Keys come from the environment or server configuration. They are not returned
  by `describe()` (provider, model, base URL host, `has_key`, capabilities) and
  are not included in error messages; upstream error bodies are discarded.
- A key from the environment is sent only to the base URL the environment or the
  provider default names. A config with its own `base_url` must supply its own
  `api_key`.
- Base URLs are checked: `http`/`https` only, no embedded credentials, query or
  fragment. Link-local and metadata addresses (`169.254.0.0/16`, `fe80::/10`,
  `fd00::/8`, `metadata.google.internal` and similar) are always blocked.
  Redirects are not followed.
- Plain `http` is allowed only to `localhost`, `127.0.0.1`, `::1` or hosts in
  `PROVIDER_ALLOWED_HOSTS` (comma-separated), for example
  `PROVIDER_ALLOWED_HOSTS=ollama,host.docker.internal` under Docker.
- Limits of this guard: `https` to private network addresses is allowed. Host
  names are resolved when the provider is built, not per request, so DNS
  rebinding is not prevented. Proxy environment variables are still honoured by
  the HTTP clients. Do not expose base URL configuration to untrusted users
  without network-level egress controls.
