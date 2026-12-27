# Decision Lab API (`/api/lab`)

Offline by default: no API key is needed. The API uses the same host, origin and Basic-auth
checks as the rest of the backend (`app/security.py`). It is a single-operator API, not a
multi-tenant one.

## Conventions

* Success: `{"success": true, "data": ...}`. Failure: `{"success": false, "error": "message"}`.
* Ids are a prefix plus 12 hex characters: `ws_ exp_ hyp_ pop_ scn_ int_ run_ obs_ met_ tour_ rep_`.
  A malformed id is 400; a well-formed unknown id is 404.
* Bodies are JSON objects of at most 256 KiB (413). Unknown fields are rejected (400).
* Lists take `offset` and `limit` (default 50, maximum 200) and return `{items, total, offset, limit}`.
* Statuses: 400 invalid, 404 not found, 409 conflicts with current state, 413 too large,
  429 rate limited or queue full.
* Rate limit (the `RATE_LIMIT_EXPENSIVE` bucket, default 30/60 s per client): starting or resuming
  runs, resuming an experiment, population preview and creation, sweeps, tournaments, reports,
  export and provider tests.

## Endpoints

| Method and path | Purpose |
|---|---|
| GET `/meta` | versions, `source_url` (`SOCIMORROW_SOURCE_URL`), limits, metric names and kinds, parameter bounds and `parameter_types` (`integer`, `number`, `boolean`) |
| GET `/templates`, `/templates/<key>` | experiment templates |
| GET `/population-templates` | population templates (synthetic) |
| GET `/providers` | providers without secrets; which one is active |
| POST `/providers/test` | `{provider?}`; one tiny request |
| GET, POST `/workspaces` | `{name, description?}` |
| GET, PATCH, DELETE `/workspaces/<ws>` | delete only when empty |
| GET, POST `/experiments` | list filters `workspace_id`, `status`, items carry `counts` of runs, scenarios and reports; create below |
| GET, PATCH, DELETE `/experiments/<exp>` | delete needs no active runs |
| POST `/experiments/<exp>/clone` | `{title?}`; copies the design, not the results |
| POST `/experiments/<exp>/archive` | read-only until resumed; needs no active runs |
| POST `/experiments/<exp>/resume` | unarchive and requeue paused runs |
| GET, POST `/experiments/<exp>/hypotheses` | `{statement, metric, direction, scenario_id?, min_effect?}` |
| PATCH, DELETE `/hypotheses/<hyp>` | |
| POST `/populations/preview` | `{template or spec, size?, seed?}`; stores nothing; `stats.opinion_histogram` has 20 equal bins over [-1, 1] |
| GET, POST `/experiments/<exp>/populations` | same body plus `name?`; the newest becomes active |
| GET `/populations/<pop>` | spec, statistics, snapshot hash |
| GET `/populations/<pop>/agents` | snapshot rows (`limit` up to 1000) |
| GET, POST `/experiments/<exp>/scenarios` | `{name, description?, baseline?, parameters?, interventions?}` |
| GET, PATCH, DELETE `/scenarios/<scn>` | a scenario with runs cannot be deleted |
| POST `/scenarios/<scn>/branch` | `{name, parameters?, add_interventions?, remove_intervention_ids?}` |
| POST `/scenarios/<scn>/interventions` | one intervention spec |
| DELETE `/interventions/<int>` | |
| POST `/experiments/<exp>/sweeps` | `{parameters: {key: [values]}, mode?: grid or one_at_a_time, base_scenario_id?}` |
| GET `/experiments/<exp>/sensitivity` | `metric?`, `reference_id?` |
| GET, POST `/experiments/<exp>/runs` | `{scenario_ids?, replicates?, agent_policy?: rule or llm}`; 202. 409 if language-model agents are asked for while the active provider is `offline` |
| GET `/runs/<run>` | status, progress, manifest, summary, usage |
| POST `/runs/<run>/pause`, `resume`, `cancel` | 202; takes effect at the next tick |
| GET `/runs/<run>/events` | `cursor`, `limit` (up to 2000) |
| GET `/runs/<run>/metrics` | per-tick rows and final metrics; `format=csv` |
| GET `/experiments/<exp>/compare` | `format=json or csv` |
| GET, POST `/experiments/<exp>/tournaments` | `{objectives?, scenario_ids?, bootstrap?, seed?}` |
| GET `/tournaments/<tour>` | `format=json or csv`; `outdated` (here and in the list) is true when a ranked run is no longer part of the current results |
| GET, POST `/experiments/<exp>/reports` | `{tournament_id?, narrative?}` |
| GET `/reports/<rep>` | `format=json or md` |
| GET `/experiments/<exp>/export` | `format=zip` (default), `json`, `csv` |
| GET `/evidence/<id>` | resolve a `run_`, `met_` or `obs_` id cited by a tournament or report |

## Creating an experiment

```json
{"workspace_id": "ws_...", "template": "product_launch", "replicates": 3, "base_seed": 7,
 "config": {"ticks": 24, "topic": "the new product", "parameters": {"influence.mu": 0.2}},
 "budget": {"max_wall_seconds": 600}}
```

Without `template`, `title`, `research_question` and `decision_objective` are required. A template
also creates its population, three scenarios and hypotheses. If `ticks` is set below a template
intervention's tick, starting runs fails with a message naming the intervention.

## Parameters and interventions

Scenario parameters are engine configuration keys under `activation.`, `feed.`, `influence.` and
`behavior.` (bounds in `GET /meta`). `ticks`, the clock and metric definitions are controlled
variables and cannot differ between scenarios. Intervention specs use the engine's fields
(`docs/engine/models.md`), for example
`{"type": "inject_post", "tick": 2, "stance": 0.6, "text": "...", "target": {"fraction": 0.6}}`.
Group names, agent ids and ticks are checked against the population when runs are created.

## Runs, progress and events

Statuses: `queued, running, paused, completed, cancelled, failed`. `progress` is `{tick, total,
fraction}`. `requested` is `pause` or `cancel` while a running run has not yet reached the tick
boundary; `resume` answers 409 until the pause has happened.

Poll events with `cursor=0`, then pass back `next_cursor`. `reset: true` means the log was
rewritten (after a resume) and reading restarted from the beginning. The log is buffered and
flushed at checkpoints and when a run stops, so it can trail `progress`.

## Server configuration

Providers are configured **only** through server environment variables (`SOCIMORROW_PROVIDER` and
the provider's key and URL, see `docs/providers.md`). Version 1 accepts no key or base URL over the
API. Limits, `LAB_DB_PATH` and `SOCIMORROW_DATA_DIR` are listed in `.env.example`.

Storage lives next to `LAB_DB_PATH` (default `backend/data/`): `lab.sqlite3` (WAL),
`events/<run_id>.jsonl`, `checkpoints/<run_id>.json` (removed when a run completes or is
cancelled). **One backend process per database**: a second process would take over the first
one's runs. On startup, runs left `running` resume from their checkpoint, or are marked `failed`
if they never wrote one; `queued` runs are queued again; `paused` runs stay paused.

PostgreSQL is **not implemented**. `app/lab/store.py` defines the `Store` interface a future
implementation would follow; the run manager and migrations currently assume SQLite.
