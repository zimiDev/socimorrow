# SociMorrow baseline audit

Status: verified baseline of `main` before the v1.0 "AI Decision Lab" work.

> **Note, 2026-12-27:** this is a historical snapshot and is not rewritten. The account billing
> lock it describes (CI and Pages blocked, Docker job never started) has since been lifted; for
> the current state see [CI status](../ci/status.md).

| Item | Value |
|------|-------|
| Code audited | `main` at `013edf1` (Merge PR #9). Branch `feature/independent-decision-lab` adds only `docs/architecture/engine-spec.md` (`b3b5b53`, docs only). |
| Scope note | Untracked work in progress on the branch (`backend/app/engine/`, `backend/app/providers/`, `backend/benchmarks/`, `backend/tests/providers/`) is **excluded**. Tests and similarity were re-run on a clean `git archive 013edf1` export with identical results. |
| Audit date | 2026-12-26 |
| Machine | Linux x86_64, Python 3.12.16 (test venv), Node v24.24.0, uv 0.13.15 |
| Git history | Starts at a single squashed import commit `8473b0e` ("CrowdMind v0.1.0", 2026-12-25). Upstream MiroFish history is not in this repository. |
| Method | Commands below were run on this machine. Results are copied from their output. Nothing in this document was estimated unless marked UNVERIFIED. |

The native engine in `docs/architecture/engine-spec.md` is a **plan**. None of it is implemented at this baseline.

---

## 1. Architecture inventory

### 1.1 Current production pipeline

```
upload (PDF/MD/TXT) ─► ontology_generator (LLM) ─► graph_builder ─► Zep Cloud graph
   ─► zep_entity_reader ─► oasis_profile_generator (LLM) + simulation_config_generator (LLM)
   ─► simulation_manager / simulation_runner ─► subprocess scripts/run_parallel_simulation.py
         (camel-oasis Twitter + Reddit environments, camel-ai model, twhin-bert recsys)
         └─ zep_graph_memory_updater writes agent actions back to Zep
   ─► report_agent (LLM ReAct loop over zep_tools) ─► report + chat / interviews (IPC to the subprocess)
   ─► analytics (read-only over recorded action logs; API only, no UI)
```

Every production run needs `LLM_API_KEY` and `ZEP_API_KEY` (`backend/app/config.py:101-102` rejects startup without `ZEP_API_KEY`). There is no offline production mode. The only key-free feature is the 35-line rule-based browser sandbox in `frontend/public/demo/engine.mjs`, which is separate from the backend.

Storage is JSON/JSONL/SQLite files under `backend/uploads/` (OASIS writes its own SQLite databases per platform). There is no application database and therefore no schema migrations.

### 1.2 Backend modules

Legend: **Prod** = on the production path of the pipeline above. **Deps**: `Z` imports `zep_cloud` directly, `z` uses Zep through the app's Zep wrappers/services, `O` imports `camel`/`oasis`, `o` produces OASIS-specific formats or drives the OASIS subprocess without importing it. Import grep: `grep -rnE '^\s*(from|import) (camel|oasis|zep_cloud)' backend/app backend/scripts`.

| Module | Lines | Role | Prod | Deps |
|--------|------:|------|:----:|:----:|
| app/__init__.py | 84 | Flask app factory, blueprints, startup reconciliation | yes | |
| app/config.py | 108 | Env configuration and validation | yes | z (key) |
| app/runtime.py | 19 | Shared environment flags | yes | |
| app/security.py | 149 | Single-operator Basic auth, Host/Origin allowlist, CSP, rate limits, error redaction | yes | |
| app/api/__init__.py | 20 | Blueprint registration | yes | |
| app/api/guards.py | 168 | Shared request validation (ids, bounds) | yes | |
| app/api/graph.py | 1006 | Project upload, ontology, graph build endpoints (10 routes) | yes | Z |
| app/api/simulation.py | 2858 | Simulation create/prepare/start/stop/status/interview endpoints (32 routes) | yes | z, o |
| app/api/report.py | 1095 | Report generation, progress, chat endpoints (18 routes) | yes | z |
| app/api/analytics.py | 166 | Analytics, compare, fork, export, manifest, usage (8 routes) | API only, no UI | |
| app/models/project.py | 331 | Project metadata persisted as JSON | yes | z (graph id) |
| app/models/task.py | 254 | Background task status (persisted) | yes | |
| app/services/ontology_generator.py | 732 | LLM extracts entity/edge types from the document | yes | z (format) |
| app/services/text_processor.py | 71 | Text chunking | yes | |
| app/services/graph_builder.py | 884 | Creates Zep graph, sets ontology, uploads chunks, waits for episodes | yes | Z |
| app/services/zep_entity_reader.py | 446 | Reads/filters entities from the Zep graph | yes | Z |
| app/services/oasis_profile_generator.py | 1262 | LLM persona generation in OASIS Twitter CSV / Reddit JSON formats | yes | z, o |
| app/services/simulation_config_generator.py | 1015 | LLM-generated time/activity/event configuration | yes | z, o |
| app/services/simulation_manager.py | 607 | Prepare pipeline orchestration and state files | yes | z, o |
| app/services/simulation_runner.py | 2383 | Spawns and monitors the OASIS subprocess, parses action logs, IPC | yes | z, o |
| app/services/simulation_ipc.py | 291 | File-based command/response IPC with the subprocess | yes | o |
| app/services/zep_graph_memory_updater.py | 791 | Writes agent actions back into Zep as episodes | yes | Z (via wrapper) |
| app/services/zep_tools.py | 1736 | Search/insight/panorama/interview tools for the report agent | yes | Z |
| app/services/report_agent.py | 2693 | ReAct report writer, section generation, chat | yes | z |
| app/services/reconcile.py | 143 | Startup reconciliation of stale runs/tasks | yes | z |
| app/services/__init__.py | 71 | Service exports | yes | |
| app/services/analytics/*.py (11 files) | 1474 | Lexicon sentiment, evolution, polarization, compare, fork, exports, manifest, limitations, usage, cache | API only | |
| app/utils/llm_client.py | 299 | OpenAI-compatible client wrapper | yes | |
| app/utils/llm_retry.py | 23 | Backoff for LLM retry loops | yes | |
| app/utils/openai_chat_compat.py | 101 | Chat Completions compatibility helpers | yes | |
| app/utils/zep.py | 169 | Shared Zep client, limits, retry | yes | Z |
| app/utils/zep_paging.py | 160 | Zep node/edge pagination | yes | Z |
| app/utils/zep_lifecycle.py | 51 | Process-local Zep graph lifecycle barrier | yes | z |
| app/utils/ontology.py | 103 | Ontology structure validation | yes | z |
| app/utils/file_parser.py | 237 | PDF/MD/TXT parsing (PyMuPDF, charset detection) | yes | |
| app/utils/ids.py | 49 | Id validation and path containment | yes | |
| app/utils/atomic_write.py | 31 | Crash-safe writes | yes | |
| app/utils/errors.py | 57 | Client-safe errors | yes | |
| app/utils/process.py | 99 | Detection of leftover simulation processes | yes | |
| app/utils/rate_limit.py | 57 | In-process token bucket | yes | |
| app/utils/usage.py | 174 | Token/latency usage tracking | yes | z |
| app/utils/locale.py | 69 | Locale helpers (English only) | yes | |
| app/utils/logger.py | 126 | Logging setup | yes | |
| scripts/run_parallel_simulation.py | 1785 | The actual simulation: OASIS Twitter + Reddit loops in a subprocess | yes | **O** |
| scripts/action_logger.py | 197 | Action log writer for the subprocess | yes | o |
| scripts/ipc_wait.py | 52 | Command-wait helpers (stdlib) | yes | |
| scripts/test_profile_format.py | 166 | Manual OASIS profile format check | no (dev) | o |
| scripts/validate_zep_cloud_integration.py | 904 | Manual live Zep Cloud validation | no (dev) | Z |

Totals at `013edf1` (measured on a `git archive` export, `cat | wc -l`): `backend/app` 22,681 lines in 55 files, `backend/scripts` 3,104 lines in 5 files, `backend/tests` 5,085 lines in 25 files.

Observation: `camel`/`oasis` are imported only by `scripts/run_parallel_simulation.py` (lines with `from camel.models import ModelFactory`, `import oasis`), which runs as a subprocess. The simulation itself is therefore entirely CAMEL-OASIS; SociMorrow code orchestrates it. `zep_cloud` is imported directly by 7 modules and indirectly used by most services.

### 1.3 Frontend

| File | Lines | Role | Prod |
|------|------:|------|:----:|
| views/Home.vue | 1140 | Landing, upload, question, history | yes |
| views/MainView.vue | 586 | Step 1-2 shell (graph + env setup), routed as `Process` | yes |
| views/SimulationView.vue | 441 | Step 2 shell | yes |
| views/SimulationRunView.vue | 456 | Step 3 shell | yes |
| views/ReportView.vue | 355 | Step 4 shell | yes |
| views/InteractionView.vue | 383 | Step 5 shell | yes |
| views/NotFound.vue | 29 | 404 page | yes |
| components/Step1GraphBuild.vue | 701 | Ontology + graph build progress | yes |
| components/Step2EnvSetup.vue | 2661 | Profiles + config preparation | yes |
| components/Step3Simulation.vue | 1328 | Run monitor, action feed | yes |
| components/Step4Report.vue | 5145 | Report rendering and agent log | yes |
| components/Step5Interaction.vue | 2571 | Chat with report agent / agents | yes |
| components/GraphPanel.vue | 1478 | D3 force graph | yes |
| components/HistoryDatabase.vue | 1386 | Past projects list | yes |
| components/LanguageSwitcher.vue | 125 | Locale switch (only `en` remains) | yes |
| components/ErrorBanner.vue | 49 | Error + retry banner | yes |
| api/{index,graph,simulation,report}.js | 359 | Axios clients (no analytics client) | yes |
| router, i18n, store, main, App | 159 | Plumbing | yes |
| utils/{markdown,pollGuard,runState}.js | 163 | Escaping markdown renderer, poll guard | yes |
| styles/theme.css | 153 | Dark/orange theme tokens | yes |
| public/demo/{engine,app}.mjs, index.html, style.css | 88 | Rule-based browser sandbox (8 personas, 5 rounds) | separate static demo |

Frontend `src/` total 19,676 lines in 31 files. No frontend code calls `/api/analytics` (`grep -rn analytics frontend/src` returns nothing).

---

## 2. Test and build results (actual)

| Check | Command | Result |
|-------|---------|--------|
| Backend unit tests | `cd backend && UV_PROJECT_ENVIRONMENT=<scratch>/venv-test uv sync --frozen -q && uv run --frozen python -m pytest tests -q` | **262 passed in 4.52s**, 0 failed |
| Frontend unit tests | `cd frontend && npm test` | **9 passed**, 0 failed (3 sandbox engine, 3 markdown, 3 polling) |
| Frontend build | `npm run build` | **Success** in 2.83s; main chunk `index-*.js` 304.39 kB (109.41 kB gzip) |
| Frontend E2E | `npx playwright test` (Chromium, preview on 127.0.0.1:4180, proxy to unused 4199) | **32 passed** in 1.0m. Every `/api` call is mocked (`frontend/e2e/mock.js`). |
| Live pipeline (LLM + Zep + OASIS) | not run | **UNVERIFIED**: needs paid/free API keys and network; not run against `backend/uploads` by rule. |
| Docker build/run | not run | **UNVERIFIED**: no local build; CI Docker job never started (billing lock, see §4). |

What the tests cover: security hardening, path traversal, reliability/reconciliation, analytics, LLM JSON parsing, ontology, and Zep contracts with fakes. 14 of the 25 backend test files are byte-identical to upstream MiroFish (see `upstream-comparison.md`). No test runs a real simulation; the OASIS subprocess is never exercised in tests.

---

## 3. Dependency audit

### 3.1 Python (`backend/uv.lock`)

- **138** `[[package]]` entries in `uv.lock` (`torch` appears twice: PyPI and `+cpu`). `uv export --no-dev` yields 134 runtime pins. Installed test venv: **135** distributions, **1.5 GB** on disk.
- Upstream lock for comparison: 185 entries (it resolved CUDA torch 2.9.1).
- Direct dependencies (`backend/pyproject.toml`): flask, flask-cors, openai, `zep-cloud==3.25.0` (line 21), httpx, `camel-oasis==0.2.5` (line 25), `camel-ai==0.2.78` (line 26), `mcp>=1.24,<2`, waitress, PyMuPDF, charset-normalizer, chardet, python-dotenv, pydantic, `torch>=2.4` (line 44, only to force the CPU wheel).
- Heavy transitive packages pulled in by camel-oasis/camel-ai: torch 2.16.0+cpu (823 MB installed), transformers 4.57.6 (59 MB), sentence-transformers 3.0.0, scipy 1.16.3 (98+30 MB), pandas 2.2.2 (52 MB), scikit-learn 1.8.0 (35 MB), sympy (42 MB), numpy, igraph 0.11.6, neo4j 5.23.0, unstructured 0.13.7, nltk. At first simulation OASIS also downloads the ~1 GB `Twitter/twhin-bert-base` model (README troubleshooting).
- Overrides in `pyproject.toml` force patched pillow, nltk, pypdf past camel-oasis pins.

**pip-audit (run)**: `uvx pip-audit -r <uv export> --no-deps --disable-pip` scanned 134 packages: **19 known vulnerabilities in 5 packages** — transformers 4.57.6 (10 entries), unstructured 0.13.7 (5), pytest 8.2.0 (2, runtime pin of camel-oasis), sentence-transformers 3.0.0 (1), pillow 13.0.0 (1, no fixed release). Every finding is covered by an ID or alias in `.github/pip-audit-ignore.txt`; all exist only because camel-oasis 0.2.5 hard-pins old versions. Removing camel-oasis from the mandatory runtime would remove all of them.

### 3.2 Node

- `npm audit` root: **0** vulnerabilities (25 lock entries). `npm audit` frontend: **0** vulnerabilities (158 lock entries).
- Runtime deps: axios, d3, vue, vue-i18n, vue-router. Dev: vite 7.3.8, @vitejs/plugin-vue, @playwright/test 1.66.1.

---

## 4. GitHub state

### 4.1 Actions runs (`gh run list --limit 40`)

All 40 listed runs from 2026-12-25 10:32 to 2026-12-26 12:45 are `failure`, except 3 Dependabot update jobs (success). Jobs inspected through `gh api repos/zimiDev/socimorrow/actions/runs/<id>/jobs` and check-run annotations:

| Run | Workflow | Jobs | Steps run | Annotation |
|-----|----------|------|----------:|------------|
| 51949673346 | CI (main, PR #9 merge) | 7 jobs (backend 3.11/3.12, frontend Node 20/22, E2E, audit, Docker) | 0 | "The job was not started because your account is locked due to a billing issue." |
| 51949673350 | CodeQL | python, javascript-typescript | 0 | same |
| 51947985440 | Build and push Docker image (tag v0.1.2) | build-and-push | 0 | same |
| 51949266836 | Dependabot Updates, uv in /backend | Dependabot | 6 | "Dependabot encountered an error performing the update" (it still opened PR #8) |

**Cause classification: billing lock (account level), not code or configuration.** No job in the inspected runs executed a single step; runs finish in 7-23 s. Consequence: CI has **never** produced a green run on GitHub; all test evidence is local. `CHANGELOG.md` already states remote CI has not run. The `Publish interactive demo` (Pages) workflow also never ran, so the public demo is unverified.

### 4.2 Pull requests (`gh pr list --state all`)

| # | Title | State |
|---|-------|-------|
| 1 | Prepare SociMorrow for launch: security, CI, demo and outreach kit | merged |
| 2 | Release 0.1.1: security updates, report and shutdown fixes | merged |
| 3 | Hotfix 0.1.2: block path traversal through ids (critical) | merged |
| 4 | Launch-readiness work: security, reliability, frontend, CI, analytics API | merged |
| 5 | Dependabot: node `22-bookworm-slim` → `26-bookworm-slim` (Dockerfile) | open |
| 6 | Dependabot: 10 GitHub Actions majors (checkout 4→7, setup-uv 6→7, setup-node 4→7, buildx 3→4, build-push 6→7, configure-pages 5→6, upload-pages-artifact 4→5, deploy-pages 4→5, metadata 5→6, login 3→4) | open |
| 7 | Dependabot npm: concurrently 9.2.5→10.1.0 (root); d3 7.9.0→7.9.2, vue-router 4.6.3→**5.7.6**, @vitejs/plugin-vue 6.0.2→6.1.2, vite 7.3.8→**8.4.5** (frontend) | open |
| 8 | Dependabot python: flask-cors 6.0.2→6.0.5, **zep-cloud 3.25.0→4.2.0**, httpx 0.28.1→0.29.0, **mcp 1.30.0→2.4.1** (changes pin to `<3`), pymupdf 1.26.7→2.3, charset-normalizer 3.4.4→3.5.3, chardet 5.2.0→7.7.0, pydantic 2.12.5→2.14.4 | open |
| 9 | New SociMorrow logo everywhere | merged |

Risk notes on the open PRs (none has CI results because of the billing lock):
- #8 is unsafe to merge as-is: `mcp>=2` reintroduces the `cannot import name 'FastMCP'` failure that 0.1.1 fixed by pinning `mcp<2` (CHANGELOG 0.1.1, README troubleshooting), and zep-cloud 4.x is a major API change against 7 modules that import `zep_cloud` directly.
- #7 has two majors (vite 8, vue-router 5) that need a build + E2E run.
- #5 moves the Docker build stage to Node 26 (outside the tested `engines` range).
- #6 is low risk but unverified.

---

## 5. Known issues

### 5.1 Markers, dead code, mocks

- `TODO|FIXME|XXX|HACK` in `backend/app`, `backend/scripts`, `frontend/src`, `frontend/public/demo`: **0** hits.
- Unused modules: none (every `app/**` module is imported somewhere). Upstream code with no callers (`views/Process.vue` — the upstream router already pointed `Process` at `MainView.vue`; `SimulationIPCServer`; the `ActionLogger`/`get_logger` pair; `utils/retry.py`) was already removed, as were the standalone single-platform `run_twitter_simulation.py`/`run_reddit_simulation.py` scripts.
- Dev-only scripts in the runtime tree: `backend/scripts/test_profile_format.py`, `backend/scripts/validate_zep_cloud_integration.py` (904 lines, manual live Zep check).
- Mock/placeholder implementations on the production path: none found. The only "mock" strings are in the Zep validation script (line 607) and report-agent defences against hallucinated tool results (`report_agent.py:1187 _strip_fake_tool_results`, called 8 times).
- The browser sandbox (`frontend/public/demo/engine.mjs`, 35 lines, 8 fixed personas, 5 rounds) is a toy illustration, not a simulation engine; it is clearly labelled as such in README.

### 5.2 Duplication and size hot spots

- `scripts/run_parallel_simulation.py:1148-1345` `run_twitter_simulation` vs `:1346-1550` `run_reddit_simulation`: difflib line ratio **0.90** — near-copy loops.
- `report_agent.py` 2693 lines; `_generate_section_react` 315 lines (1303), `_generate_report` 235 lines (1631); the tool-result stripping/parsing sequence repeated across 8 call sites.
- Very long functions: `api/graph.py:507 _build_graph_impl` 381 lines; `api/simulation.py:400 prepare_simulation` 306; `api/simulation.py:1513 start_simulation` 303; `api/report.py:47 generate_report` 298; `simulation_runner.py:512 start_simulation` 281.
- Business logic in route handlers: `api/simulation.py` is 2858 lines with 32 routes.
- Frontend monoliths: `Step4Report.vue` 5145 lines, `Step2EnvSetup.vue` 2661, `Step5Interaction.vue` 2571.
- Error handling: 167 `except Exception` sites in app/scripts, 12 of them `except Exception: pass` in `app`, 4 bare `except:`.

### 5.3 Claims and wording

- The product question is framed as prediction: `locales/en.json:60` ("writes the prediction report"), `:69`, `:74-80` ("Predict how …", unclear-question warning says "This doesn't look like a prediction question"); `README.md:29,62,119` ("prediction report").
- The report prompt contradicts itself: `report_agent.py:583` "never call it a prediction or forecast", then `:584` "Focus on predicted outcomes" and `:585` "The words and actions of agents in the simulated world are predictions of future human behavior" (an unsupported scientific claim given to the LLM as fact); also `:592-629` "core predictive findings", "Prediction scenario".
- `zep_tools.py:181-185` labels tool output "Deep Future Prediction Analysis" / "Relevant predicted facts".
- README elsewhere correctly says results are not validated forecasts (`README.md:25`), so the docs disagree with the UI and prompts.
- `docs/launch/*` and the sandbox benchmark are limited to the toy demo; no benchmark of the real pipeline exists.

### 5.4 Missing vs. stated or planned features

- Analytics API (8 routes) has no UI (`CHANGELOG.md` "The UI for these is not built yet"; no `analytics` reference in `frontend/src`).
- No experiment workspace, what-if/variant comparison UI, decision tournament, or offline engine (all are v1.0 goals in `docs/architecture/engine-spec.md`, unimplemented).
- No native simulation engine: the run is camel-oasis in a subprocess; pause/resume/checkpoint do not exist (only start/stop/close-env).
- Sentiment is a small hand-written lexicon (`services/analytics/sentiment.py:1-52`, `LEXICON_VERSION = "1"`), not validated.
- Only English locale remains; `LanguageSwitcher.vue` still ships.

### 5.5 Security posture

- Single-operator model by design (`security.py:1` "Not a multi-tenant authorization layer"): optional HTTP Basic credentials from `SOCIMORROW_USERNAME`/`SOCIMORROW_PASSWORD` (`config.py:29`, `:97-98`); required only by `serve.py:13-14`. The dev server (`run.py`) runs without auth on 127.0.0.1 by default.
- No users, roles, sessions, CSRF tokens or per-project ownership; anyone with the credentials sees and deletes everything.
- Host allowlist, Origin check, CSP, rate limits and redaction are in place and tested (`tests/test_security.py`, `test_hardening.py`, `test_path_traversal.py`).
- Rate limiting and simulation state are process-local (`utils/rate_limit.py`, `serve.py:41` single Waitress process, 8 threads); horizontal scaling is not supported.
- Supply chain: 19 accepted Python advisories pinned by camel-oasis (§3.1).
- The OASIS subprocess loads a Hugging Face model at runtime (download from the network at first run).

### 5.6 UX gaps

- Only 9 `@media` rules in the whole app (6 in components/views, 3 in `styles/theme.css`); `Step2EnvSetup`, `Step3Simulation`, `GraphPanel`, `MainView`, `SimulationRunView`, `ReportView` and others have none. E2E checks only that header elements do not overlap at 390/834/1440 px; content layout on mobile is untested.
- No analytics/comparison screens; results are a long LLM-written report.
- Long LLM-bound waits (graph build, profile generation) with progress only from polling.
- English-only after removing Chinese; UI still shows a language switcher.

### 5.7 Deployment gaps

- Docker image is amd64-only (`Dockerfile:1-2`, `docker-compose.yml` `platform: linux/amd64`) because camel-ai pins `psutil<6`; upstream built amd64+arm64.
- Docker build/run never verified (no local run; CI blocked).
- Image size UNVERIFIED; venv alone is 1.5 GB plus the 1 GB model cache.
- Public Pages demo never deployed (workflow blocked by billing).
- Version strings disagree: `backend/pyproject.toml` and `frontend/package.json` say `0.1.2`, CHANGELOG has unreleased v0.2.0 work merged to main.

---

## 6. Prioritized deficiencies

| # | Sev | Deficiency | Evidence |
|---|-----|-----------|----------|
| 1 | Critical | The simulation engine is entirely inherited CAMEL-OASIS run in a subprocess; there is no SociMorrow engine. | `backend/scripts/run_parallel_simulation.py` (imports `oasis`, `camel`); token similarity 0.94 to upstream |
| 2 | Critical | No offline / key-free production path; Zep Cloud is mandatory at startup. | `backend/app/config.py:101-102`; `pyproject.toml:21,25,26` |
| 3 | Critical | CI has never run on GitHub (account billing lock); every quality claim is local-only. | runs 51949673346, 51949673350, 51947985440 annotations |
| 4 | High | Production backend is structurally the upstream code with translated strings: 34 of the 36 shared Python files keep every upstream function/class, the other 2 only dropped uncalled code; code-token similarity 0.74-1.00. | `docs/audit/upstream-comparison.md` §2, §4 |
| 5 | High | "Prediction" framing contradicts README limitations; report prompt tells the LLM agent actions "are predictions of future human behavior". | `report_agent.py:583-585`, `zep_tools.py:181-185`, `locales/en.json:60,69-80`, `README.md:62,119` |
| 6 | High | 19 accepted Python advisories and a 1.5 GB install (torch, transformers, unstructured) exist only because of camel-oasis pins. | §3.1; `.github/pip-audit-ignore.txt` |
| 7 | High | Analytics API is not connected to any UI; no experiment/what-if/tournament workflow. | `grep analytics frontend/src` = 0; `CHANGELOG.md` Unreleased |
| 8 | High | Open Dependabot PR #8 would break simulations (`mcp>=2` FastMCP import) and bump zep-cloud a major version. | PR #8 diff `mcp>=1.24,<3`, `zep-cloud==4.2.0` |
| 9 | High | No test exercises a real or simulated run end-to-end; E2E fully mocks the API; 14 backend test files are verbatim upstream Zep contract tests. | `frontend/e2e/mock.js`; `backend/tests/test_zep_*` |
| 10 | Medium | Monolithic route handlers and services (2858-line `api/simulation.py`, 300+ line functions) mix HTTP and business logic. | §5.2 |
| 11 | Medium | Twitter/Reddit loops duplicated (ratio 0.90). | `run_parallel_simulation.py:1148-1550` |
| 12 | Medium | Docker amd64-only and never built/run; image size unknown. | `Dockerfile:1-2` |
| 13 | Medium | Frontend monolith components (5145-line `Step4Report.vue`); minimal responsive CSS. | §1.3, §5.6 |
| 14 | Medium | No pause/resume/checkpoint; run state is process-local; recovery only marks stale runs failed. | `services/reconcile.py`; `serve.py:41` |
| 15 | Medium | Single-operator Basic auth only; no per-project authorization. | `security.py:1`, `config.py:29,97` |
| 16 | Medium | Unvalidated lexicon sentiment used for "opinion" analytics. | `services/analytics/sentiment.py:1-52` |
| 17 | Low | Version mismatch (0.1.2 in manifests vs unreleased 0.2.0 on main). | `backend/pyproject.toml:3`, `frontend/package.json:4` |
| 18 | Low | 167 broad `except Exception` handlers (12 silent `pass`). | grep counts §5.2 |
| 19 | Low | Dev scripts shipped in the runtime image (`scripts/validate_zep_cloud_integration.py`, `scripts/test_profile_format.py`). | `Dockerfile` `COPY backend ./` |
| 20 | Low | Leftover language switcher with a single locale. | `components/LanguageSwitcher.vue` |
