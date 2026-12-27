# Troubleshooting

## Core (Decision Lab)

### Starting the server

| Message or symptom | Cause and fix |
|---|---|
| `Refusing to listen on '...' without a login` | `run.py` was given a non-loopback `FLASK_HOST`. Set `SOCIMORROW_USERNAME` and `SOCIMORROW_PASSWORD`. |
| `FLASK_DEBUG exposes a debugger` | Unset `FLASK_DEBUG`, or listen on loopback. |
| `Production requires SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD.` | `serve.py` and Docker always need a login. |
| `Set both SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD, or neither` | Only one of the two is set. |
| `Build the frontend with npm run build first.` | `serve.py` needs `frontend/dist`; or set `FRONTEND_DIST`. |
| Port 3000 or 5001 in use | Set `FRONTEND_PORT` and/or `FLASK_PORT` in `.env`. |

`GET /health` says the process is up. `GET /ready` answers `503` with the failed check (engine,
data directory, database, frontend build). Every response has an `X-Request-ID` to search the
logs for; `LOG_DIR` moves the logs and `LOG_FORMAT=json` writes JSON lines.

### Requests refused

| Response | Cause and fix |
|---|---|
| `401 Authentication required` | Send HTTP Basic credentials. |
| `403 Host not allowed; set TRUSTED_HOSTS` | Add the host name or IP you use to `TRUSTED_HOSTS`. |
| `403 Origin not allowed` | Add the UI's origin to `SOCIMORROW_ALLOWED_ORIGINS`. |
| `429 Too many requests` | Wait for `Retry-After`. `RATE_LIMIT_EXPENSIVE` and `RATE_LIMIT_AUTH` set the limits. |
| `429 too many runs are queued` | Wait, cancel runs, or raise `LAB_MAX_QUEUED_RUNS`. |
| `413 Request body is too large` | Lab bodies are limited to 256 KiB. |
| `400` naming an unknown field or parameter | Unknown fields are rejected. `ticks` and the clock cannot differ between scenarios. |

### Experiments and runs

| Message or symptom | Cause and fix |
|---|---|
| `configure a population first` | `POST /experiments/<exp>/populations`, or create from a template. |
| `the experiment needs a baseline scenario` | Create one scenario with `"baseline": true`. |
| `... tick is beyond the N simulated ticks` | Lower the intervention's `tick` or raise `config.ticks`. |
| `... unknown group` or `unknown agent id` | The intervention target does not exist in the population. |
| `no completed runs for the current design` | Runs are still going, or you changed the design since. Start new runs. |
| `a tournament needs at least two scenarios with completed runs` | Run at least two scenarios on the same seeds. |
| `the tournament is based on outdated runs; run a new one` | The design or results changed after that tournament. |
| `the experiment is archived; resume it first` | `POST /experiments/<exp>/resume`. |
| `the run is still pausing; try again` | Pause takes effect at the next tick. |
| Run `cancelled` with `budget exceeded for ...` | Raise the experiment's `budget` or the matching `LAB_MAX_*` limit. |
| Run `failed`: `interrupted before the first checkpoint` | The server stopped early in the run. Start it again. |
| Runs resume or fail unexpectedly | Two backend processes are sharing one database. Run exactly one per `LAB_DB_PATH`. |
| Results differ between machines | See [determinism limits](engine/models.md#determinism-and-its-limits). |
| Posts read like templates | The rule policy writes template text. Only stance matters. |

### Model providers

| Message or symptom | Cause and fix |
|---|---|
| A key is in `.env` but the lab does not use it | Intended: set `SOCIMORROW_PROVIDER`. The default is `offline`. |
| Text starts with `[offline heuristic]` | The offline provider is a placeholder, not a model. |
| `provider not available: ...` | Missing key, model or base URL; see [providers](providers.md). |
| Plain `http` base URL refused | Allowed only for localhost or hosts in `PROVIDER_ALLOWED_HOSTS` (e.g. `ollama` under Docker). |
| `usage` shows fallbacks | Invalid replies, provider errors or a spent budget fell back to the rule policy. |
| Cost is empty | No prices are built in; set `SOCIMORROW_PRICES`. |

`POST /api/lab/providers/test` sends one tiny request (it spends a few tokens on paid providers).

### Browser demo

It needs to be served over HTTP (`python -m http.server 8080 --directory frontend/public`, then
`/demo/`); opening `index.html` from disk does not work.

## Legacy pipeline (optional)

| Message or symptom | Cause and fix |
|---|---|
| `503 legacy pipeline disabled` | Install the extra (`npm run setup:legacy`) **and** set `SOCIMORROW_ENABLE_LEGACY=true`. If the flag is set, check the log for missing modules. |
| `503 legacy pipeline not configured: set ZEP_API_KEY` | Add a Zep Cloud key to `.env`. |
| `LLM_API_KEY is not configured` | Set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL_NAME`. |
| `ZEP_API_URL is not supported` | Only Zep Cloud is supported; unset it. |
| Packages disappear after `uv sync` | Use `uv sync --extra legacy`. |
| `cannot import name 'FastMCP'` | Reinstall with `cd backend && uv sync --extra legacy` (needs `mcp<2`). |
| First simulation stuck at round 0 | The model (about 1 GB) is downloading; `npm run setup:model` does it in advance. |
| `429` or `503` from the LLM | Provider rate limit or overload: fewer rounds, wait, or another model. |

## Still stuck

Open a [bug report](https://github.com/zimiDev/socimorrow/issues) without keys, documents or
personal data. Report vulnerabilities as described in [SECURITY.md](../SECURITY.md).
