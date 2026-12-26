# Legacy pipeline (optional)

SociMorrow started from [MiroFish](https://github.com/666ghj/MiroFish) (AGPL-3.0). The
document-to-simulation pipeline inherited from it is now an optional, isolated integration.
The default runtime (native engine, Decision Lab, model providers, web server) neither
installs nor imports it. See [NOTICE](../NOTICE) and [LICENSE](../LICENSE) for attribution and
terms, and [the upstream comparison](audit/upstream-comparison.md) for what is shared.

## What it contains

| Stage | Code |
|-------|------|
| Upload and ontology extraction | `app/api/graph.py`, `services/ontology_generator.py`, `utils/file_parser.py` |
| Knowledge graph and agent memory (Zep Cloud) | `services/graph_builder.py`, `services/zep_*.py`, `utils/zep*.py` |
| Agent profiles and simulation config | `services/oasis_profile_generator.py`, `services/simulation_config_generator.py` |
| Simulation (camel-oasis, Twitter and Reddit) | `services/simulation_manager.py`, `services/simulation_runner.py`, `scripts/run_parallel_simulation.py` |
| Report, chat and interviews | `services/report_agent.py`, `services/simulation_ipc.py` |
| Analytics over recorded runs (API only) | `app/api/analytics.py`, `services/analytics/` |

It serves `/api/graph`, `/api/simulation` and `/api/report`.

## Why it remains

It covers something the Decision Lab does not: building agents from an uploaded document and
simulating them with language-model agents on OASIS. It is kept for people who use that
workflow. It may be removed in a later release.

## Enable it

Install the extra, then set the flag. Both are needed.

```bash
npm run setup:legacy   # cd backend && uv sync --extra legacy
npm run setup:model    # optional: pre-download the OASIS model (about 1 GB)
```

In `.env`:

```env
SOCIMORROW_ENABLE_LEGACY=true
LLM_API_KEY=...
LLM_BASE_URL=...
LLM_MODEL_NAME=...
ZEP_API_KEY=...
```

A plain `uv sync` removes the legacy packages again; repeat `--extra legacy` when you sync.

Docker:

```bash
docker build --build-arg WITH_LEGACY=1 -t socimorrow:legacy .
```

With Compose, uncomment `WITH_LEGACY` and `SOCIMORROW_ENABLE_LEGACY` in `docker-compose.yml`.

## When it is off

Every legacy route answers `503` with `{"success": false, "error": "legacy pipeline disabled"}`.
The same happens, with an error in the server log, if the flag is set but the extra is not
installed. Startup recovery of unfinished legacy runs happens only when the pipeline is enabled.
The document-workflow screens of the web UI depend on these routes, so they do not work while
it is off.

## Limitations

- Needs a language-model API key and a [Zep Cloud](https://app.getzep.com/) key; uploaded
  material is sent to both services. There is no offline mode.
- Large install (PyTorch, transformers, camel-oasis) compared with the core runtime.
- `camel-oasis` hard-pins old packages with known advisories. They are listed, with reasons, in
  `.github/pip-audit-ignore.txt` and affect this extra only.
- Because one lock file covers both variants, the pins of the extra also constrain shared
  packages; in particular the development `pytest` is held at camel-oasis's version.
- Token use is high. Runs cannot be paused or resumed, and results are not calibrated
  forecasts.
- Python 3.11 or 3.12. The container is tested on linux/amd64 only.

## Tests

`uv run python -m pytest tests` runs the core tests and reports legacy test modules as skipped
when the extra is not installed. With `uv sync --extra legacy` the whole suite runs.
