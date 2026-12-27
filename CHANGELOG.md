# Changelog

All notable changes to SociMorrow are documented here.

## [Unreleased]

## [1.0.0] - 2026-12-27

SociMorrow becomes an AI Decision Lab for multi-agent decision experimentation, with its own simulation engine. Results come from synthetic, uncalibrated models and are not forecasts of real opinion.

CI: on 2026-12-26 the main-branch [CI #27](https://github.com/zimiDev/socimorrow/actions/runs/51986558352) and [CodeQL #10](https://github.com/zimiDev/socimorrow/actions/runs/51986558311) passed at `e411e04` (v0.1.x code). The v1.0 changes are verified by the CI run on their pull request.

### Added
- Native event-driven multi-agent engine (`backend/app/engine`), independent of the legacy stack: seeded PCG32 randomness, four network types, synthetic populations, rule-based behaviour, bounded-confidence influence, diffusion, interventions, budgets, pause/resume/cancel, checkpoints and crash recovery.
- Decision Lab domain layer and `/api/lab`, stored in SQLite with versioned migrations: workspaces, experiments, hypotheses, population snapshots, scenarios, interventions and replicated runs.
- What-If tools: scenario branching, parameter sweeps and one-at-a-time sensitivity.
- Decision Tournament: weighted sum and TOPSIS, thresholds, bootstrap rank stability, downside risk, dominance and rule-based counterarguments with evidence ids.
- Lab analytics: t-based 95% confidence intervals, Hedges' g, between-run variability and opinion dynamics, labelled observed, heuristic or estimate.
- Evidence-linked decision reports (optional, separately marked language-model narrative), experiment templates and zip/JSON/CSV exports.
- Provider layer: offline (default), OpenAI-compatible, Anthropic, Gemini and Ollama, with retries, budgets, usage tracking and validated structured output.
- Experiment-first web UI for the lab.
- `SOCIMORROW_DATA_DIR` moves the database, uploads and logs.
- Redirects from the old legacy URLs (`/process/...`, `/simulation/...`, `/report/...`, `/interaction/...`) to `/legacy/...`.
- Hypotheses without a minimum effect are marked "supported (below practical threshold)" when the difference is negligible.
- Offline browser Decision Lab demo on a JavaScript port of the engine.
- Operations: `GET /health` and `GET /ready`, request ids, optional JSON logs, graceful shutdown that checkpoints active runs, and a release workflow that attaches a source-and-UI archive with checksums.
- Documentation: architecture, engine and lab references, methodology, deployment, providers, troubleshooting, limitations, worked examples, roadmap, Code of Conduct, issue forms and PR template.
- Legacy pipeline analytics API: lexicon sentiment and stance, opinion evolution by round, polarization, scenario comparison, fork with overrides, reproducibility manifest, JSON/CSV/zip exports, token/latency usage tracking (cost only when prices are configured) and a limitations block with bootstrap confidence intervals. See `docs/features/analytics.md`. No UI for it.
- Legacy pipeline: `DELETE /api/simulation/<id>`; optional `seed` on start.
- Frontend: error states with Retry, responsive header, faster graph rendering, keyboard and screen-reader fixes, 404 page, upload rejection reasons, lazy-loaded routes and a Playwright E2E suite.
- CI workflow definitions: Python/Node matrix, dependency audits, Docker build smoke test, E2E jobs, CodeQL and Dependabot.

### Changed
- Fonts are self-hosted; the UI no longer requests Google Fonts.
- The MiroFish-derived document pipeline is now an optional integration: it needs the `legacy` extra and `SOCIMORROW_ENABLE_LEGACY=true`, otherwise its routes return 503. Its UI moved under `/legacy`.
- The core install no longer includes camel-oasis, camel-ai, zep-cloud or torch, and starts without LLM or Zep keys.
- Docker builds the core runtime by default (`WITH_LEGACY=1` adds the pipeline), installs from `uv.lock`, has a HEALTHCHECK and is amd64-only; `requirements*.txt` removed.
- New SociMorrow logo (orbit "S" mark) everywhere. The previous mark is no longer used.
- The Flask reloader is opt-in (`FLASK_USE_RELOADER=true`).
- Generated legacy reports end with a Limitations section.

### Removed
- `backend/scripts/test_profile_format.py`.
- Markdown issue templates, replaced by issue forms.

### Security
- SQL identifiers are resolved from schema-owned maps and quoted; typed lab errors preserve the documented shutdown response without exposing internal exception messages. Regression coverage added.
- Internal security audit of the engine, lab, providers and API (`docs/security/audit-v1.md`); 11 findings fixed (3 medium, 8 low), including atomic login rate limiting, refusal to listen beyond loopback without a login, per-request language-model budget enforcement, run queue cap, SSRF hardening and report/export escaping.
- Strict id validation and contained paths everywhere; recursive error redaction; escaping markdown renderer and CSP against stored XSS; Host allowlist (`TRUSTED_HOSTS`) against DNS rebinding; rate limits for expensive endpoints and failed logins; parameter bounds; upload checks; LLM client timeouts.
- Legacy pipeline: graph reads limited to local projects; report chat history filtering.
- Dependencies: OSV advisory entries in the lockfile reduced from 564 (34 packages) to 27 (6 packages held back by camel-oasis, documented in `.github/pip-audit-ignore.txt`). The held-back packages belong to the optional legacy extra.

### Fixed
- Opening or refreshing the simulation page no longer force-restarts a running or finished simulation; restarting ends the previous process.
- Startup reconciliation of runs, preparations, reports and tasks left over from a crash or restart.
- Single-platform runs now complete; COMPLETED only when every requested platform finished; atomic state writes; concurrent prepare/report guarded; tasks persisted; bad input returns 400 instead of 500.
- Docker runtime image includes the `locales` files.

### Known limitations
Models are uncalibrated; provider adapters were mostly tested against mock transports (one small budgeted run sent 30 real requests through the OpenAI-compatible adapter to Gemini's OpenAI-compatible endpoint: 17 ok, 12 x 429, 1 x 503, see `docs/benchmarks/results.md`; the Anthropic, native Gemini and Ollama adapters have not been tested against real servers); single operator, SQLite only; the final release deployment and public v1.0 demo are not yet verified. The PR has remote CI evidence including Docker smoke tests; check its latest status before release. See `docs/limitations.md`.

## [0.1.2] - 2026-12-26

### Security
- Fixed a critical path traversal: `DELETE /api/report/..` (or `.`) could delete the whole `uploads/` folder, and ids sent in request bodies (e.g. `simulation_id: "../../x"`) could create or read directories outside `uploads/`. Every project, simulation, report and task id is now checked to be a single safe path segment, both on incoming requests (400 on invalid ids) and in the storage path helpers, which refuse any path that leaves its base directory.
- Regression tests in `backend/tests/test_path_traversal.py`.

Upgrade recommended for everyone running v0.1.0 or v0.1.1, especially on a network-reachable host.

## [0.1.1] - 2026-12-26

### Added
- `NOTICE` file crediting the original MiroFish authors.
- API-key-free deterministic browser sandbox with scenario comparison, opinion distributions, agent inspection, round history and a reproducible micro-benchmark.
- Single-operator authentication, configurable CORS allowlist, API error redaction, production same-origin WSGI serving and security tests.
- Launch materials, a separate opt-in Pages demo workflow and contributor instructions.
- Home page: "Try an example" button with a sample document and question, guidance text for uploads and questions, example question chips, and an inline warning for unclear questions.
- README rewritten with a plain-language overview, quick start, provider examples (Gemini, OpenAI, Claude, Ollama) and troubleshooting. The logo now adapts to GitHub's dark theme.

### Changed
- Easier setup: `npm run setup:all` now installs the CPU build of PyTorch on Linux and Windows straight from the lock file (no multi-GB NVIDIA CUDA download, no separate CPU script) and pre-downloads the agent model (`npm run setup:model`).
- `.env.example` is ready for free Google Gemini; only two keys need to be pasted. Optional settings are commented out.
- Ports are configurable with `FLASK_PORT` / `FRONTEND_PORT` in `.env`; the dev proxy and the allowed origins follow them.
- Aligned Node.js requirements with Vite 7; CI uses Node 22 and an explicit CPU torch install.
- Docker builds static frontend assets and serves them with Waitress instead of development servers.
- Clarified the exploratory nature of simulation outputs and upstream attribution.
- Renamed the project (formerly CrowdMind) to SociMorrow (Social + Tomorrow): new name, orbit logo and icon.
- New dark SociMorrow theme across the whole app.
- Home page copy rewritten in plain language; removed unverified claims.

### Fixed
- Report agent lost tool parameters when the model (e.g. Gemini) returned a flat tool call (`{"name": ..., "query": ...}`), so searches ran empty ("Zep search query must not be empty"). All common tool-call shapes are now normalized.
- Server shutdown left a completed simulation's process (kept alive for interviews) running and logged "did not complete cleanup safely". It is now terminated cleanly.
- Frontend dependencies updated (Vite, axios, vue-i18n and others); `npm audit` reports 0 vulnerabilities.
- Simulations never reached "completed", so reports could not be generated. The runner now publishes completion while keeping the environment alive for interviews.
- Short simulations produced no agent activity because the simulated clock started at midnight. It now starts at 08:00, and at least one agent acts per round.
- Simulations failed with `cannot import name 'FastMCP'`: pinned `mcp<2`, required by camel-ai.

## [0.1.0] - 2026-12-25

First SociMorrow release, by zimiDev.

### Changed
- Rebranded the project as **SociMorrow**, with a new name, logo, icon and README.
- Translated the whole codebase to English: UI, API messages, logs, comments and every LLM prompt.
- Rewrote the LLM prompts as English prompts, and updated the report and interview parsers to match.
- Made English the default and only locale. Removed the Chinese locale, fonts and docs.
- Made simulations region-neutral: a generic UTC daily activity pattern replaces the hard-coded China (UTC+8) schedule, and agent countries are inferred from the source material.
- Made the LLM configuration provider-neutral, so it works with any OpenAI-compatible API.
- `docker-compose.yml` now builds the image locally.

### Removed
- Upstream promotional material, sponsor branding, demo media and GitHub star-history tooling.
