# SociMorrow vs upstream MiroFish

Status: technical comparison of SociMorrow `main` (`013edf1`) with upstream MiroFish. Factual observations only.

## 1. What was compared

| Item | Value |
|------|-------|
| SociMorrow | `013edf1` (Merge PR #9), exported with `git archive` (untracked work in progress on the branch excluded) |
| Upstream | `https://github.com/666ghj/MiroFish` default branch, commit `7657031ac01184afe2cb220f5ee3545573b5e843` (2026-10-02, "chore: update Star History (#832)"), fetched with `git clone --depth 1 --filter=blob:limit=200k` on 2026-12-26 |
| Fork point | **UNVERIFIED.** SociMorrow history starts with a squashed import (`8473b0e`, 2026-12-25), so the exact upstream commit it came from is not recorded. The compared upstream commit predates the import, and 14 upstream test files are byte-identical in SociMorrow, which is consistent with this commit (or one close to it) being the base. |
| Language | Upstream code comments, docstrings, log messages, LLM prompts and UI strings are largely Chinese (e.g. 614 of 2,619 lines of `report_agent.py` contain CJK characters). SociMorrow translated all of them to English (0 CJK lines remain in shared files except 4 in `oasis_profile_generator.py`) and removed `locales/zh.json`. Translation alone changes many lines, so raw line similarity understates how much code is shared. |

### Method

Computed with Python `difflib.SequenceMatcher(autojunk=False).ratio()`, scripts kept in the audit scratch directory:

- **Line ratio**: on raw file lines (both versions). Sensitive to translation and reformatting.
- **Code-only ratio (Python)**: on logical lines from `tokenize`, with comments dropped and every string / f-string literal replaced by a placeholder. This removes the effect of translating comments, docstrings, prompts and log text, and measures the remaining program structure.
- **Code-only ratio (Vue/JS)**: on lines with comments removed, quoted strings and template text nodes replaced by placeholders (regex approximation, less exact than the Python tokenizer).
- **Upstream defs kept**: functions/classes (by name, via `ast`) present in both versions / present upstream; `+N new` = names only in SociMorrow.
- **Status**: `inherited-unchanged` = line ratio ≥ 0.98; `inherited-modified` = present in both with lower ratio; `new-in-SociMorrow`; `removed` = only upstream. Path mapping is 1:1 (no files were moved or renamed between the trees).

These ratios are a technical observation about text overlap per file. They are **not** a measure of authorship, effort or originality and must not be summed into an "original code" percentage.

## 2. Summary

| Area | inherited-unchanged | inherited-modified | new | removed |
|------|---:|---:|---:|---:|
| Backend app + scripts (files / SociMorrow lines) | 4 / 415 | 32 / 22,709 | 24 / 2,661 | 3 (`utils/retry.py`, `scripts/run_reddit_simulation.py`, `scripts/run_twitter_simulation.py`) |
| Backend tests | 14 / 2,618 | 4 / 796 | 7 / 1,671 | 0 |
| Frontend src + locales | 0 | 25 / 20,017 | 6 / 394 (+ sandbox `public/demo`, 88 lines) | 2 (`views/Process.vue`, `locales/zh.json`) |
| Frontend tests (unit + E2E) | 0 | 0 | 7 / 399 | 0 |

Key observations:

1. **Every production pipeline module is inherited.** 27 of the 28 upstream `backend/app` modules (all except `utils/retry.py`, replaced by `utils/llm_retry.py`) still exist at the same paths with the same responsibilities. Code-only similarity of the 36 shared non-test Python files is 0.74-1.00 (median 0.96); 34 of 36 keep every upstream function and class name, and the other 2 (`simulation_ipc.py`, `scripts/action_logger.py`) only lost classes that had no callers upstream (`SimulationIPCServer`, `ActionLogger`/`get_logger`).
2. **The simulation engine is unchanged in kind.** `scripts/run_parallel_simulation.py` (code-only 0.94, 33/33 upstream defs kept) still drives `camel-oasis` Twitter and Reddit environments with a `camel-ai` model. SociMorrow's changes there are seeding (`seed_everything`, `platform_rng`), round planning, the 08:00 clock start and IPC wait helpers.
3. **Zep Cloud remains the graph and memory layer**: `graph_builder.py` 0.99, `zep_entity_reader.py` 1.00, `zep_graph_memory_updater.py` 1.00, `zep_tools.py` 0.98, `utils/zep*.py` 0.96-1.00 code-only.
4. **The frontend workflow is the upstream five-step workflow** (`Step1GraphBuild` … `Step5Interaction`, `GraphPanel`, `HistoryDatabase`) restyled: normalized similarity 0.85-0.93 for the step components and shells; API clients `api/graph.js`, `api/index.js`, `api/simulation.js` normalize to 1.00. `Home.vue` (0.74) and `App.vue` (0.59) changed most (new landing copy, theme, header).
5. **New SociMorrow code** is concentrated in cross-cutting layers: security (`security.py`, `api/guards.py`, `utils/ids.py`, `utils/rate_limit.py`, `utils/errors.py`), reliability (`services/reconcile.py`, `utils/atomic_write.py`, `utils/process.py`, `scripts/ipc_wait.py`, `utils/llm_retry.py`), usage tracking (`utils/usage.py`), the analytics package (11 files, 1,474 lines, API only), the browser sandbox, theme CSS, markdown escaping, polling guards, and tests for those.
6. **Upstream tests are carried over**: 14 backend test files are byte-identical to upstream (mostly Zep contract/barrier tests with fakes); SociMorrow added 7 test files (1,671 lines) plus 9 frontend unit tests and 32 Playwright tests.

## 3. Production subsystems still inherited

| Subsystem | Modules | Status | Upstream runtime dependency |
|-----------|---------|--------|-----------------------------|
| Document parsing, chunking | `utils/file_parser.py`, `services/text_processor.py` | inherited-modified (upload checks added) | PyMuPDF |
| Ontology extraction | `services/ontology_generator.py`, `utils/ontology.py` | inherited (code-only 1.00; prompts translated) | LLM (OpenAI-compatible) |
| Knowledge graph build | `services/graph_builder.py`, `api/graph.py` | inherited (0.99 / 0.91) | **zep-cloud 3.25.0** |
| Entity read / filtering | `services/zep_entity_reader.py`, `utils/zep_paging.py` | inherited-unchanged in code | **zep-cloud** |
| Agent profile generation | `services/oasis_profile_generator.py` | inherited (0.94) | LLM; OASIS profile formats |
| Simulation configuration | `services/simulation_config_generator.py` | inherited (0.96); region-neutral schedule | LLM |
| Simulation orchestration | `services/simulation_manager.py`, `services/simulation_runner.py`, `services/simulation_ipc.py`, `api/simulation.py` | inherited-modified (0.74-0.90; lifecycle fixes, reconciliation, seed) | subprocess + file IPC |
| Simulation execution | `scripts/run_parallel_simulation.py`, `scripts/action_logger.py` | inherited (0.94 / 0.79) | **camel-oasis 0.2.5, camel-ai 0.2.78**, torch, twhin-bert model |
| Agent memory write-back | `services/zep_graph_memory_updater.py` | inherited-unchanged in code | **zep-cloud** |
| Report agent and chat | `services/report_agent.py`, `services/zep_tools.py`, `api/report.py` | inherited (0.93 / 0.98 / 0.88); tool-call normalization and limitations section added | LLM, **zep-cloud** |
| Agent interviews | `zep_tools.interview_agents`, IPC to OASIS subprocess | inherited | camel-oasis |
| Frontend workflow | 5 step components, 5 view shells, `GraphPanel`, `HistoryDatabase`, API clients | inherited-modified (restyled, translated, a11y/error states) | Vue 3, D3, axios, vue-i18n |

Not inherited (SociMorrow-only): security layer, startup reconciliation, atomic state writes, usage tracking, analytics API, sandbox demo, CI/CodeQL/Dependabot workflows, E2E suite, Docker rewrite (lockfile-based, non-root, healthcheck; Dockerfile line ratio 0.03), NOTICE.

### Shared runtime dependencies

Identical pins in both `pyproject.toml` files: `zep-cloud==3.25.0`, `camel-oasis==0.2.5`, `camel-ai==0.2.78`, plus flask, flask-cors, openai, httpx, PyMuPDF, charset-normalizer, chardet, python-dotenv, pydantic. SociMorrow added `mcp>=1.24,<2` (fix for camel-ai's FastMCP import), `waitress`, explicit CPU `torch>=2.4`, and overrides for pillow/nltk/pypdf. Upstream lock: 185 packages (CUDA torch 2.9.1); SociMorrow lock: 138 entries (torch 2.16.0+cpu). Frontend runtime dependencies are the same five packages (axios, d3, vue, vue-i18n, vue-router).

### Infrastructure and documentation

| File | Line ratio | Note |
|------|---:|------|
| LICENSE | 1.00 | AGPL-3.0 text unchanged |
| NOTICE | new | Credits MiroFish Team and CAMEL-AI OASIS; states modifications by zimiDev |
| README.md | 0.28 | Rewritten in English; attribution kept (`README.md:247-253`) |
| Dockerfile | 0.03 | Rewritten (multi-stage, uv.lock, non-root, healthcheck, amd64 only; upstream image built amd64+arm64) |
| docker-compose.yml | 0.27 | Local build, loopback port, named volumes |
| .env.example | 0.11 | Rewritten for provider-neutral LLM config and auth |
| package.json (root) | 0.52 | Setup/model-download scripts added |
| .github/workflows | — | Upstream: `docker-image.yml`, `update-star-history.yml`. SociMorrow: `ci.yml`, `codeql.yml`, `demo-pages.yml`, `docker-image.yml` (0.59 vs upstream); star-history tooling removed |
| Upstream-only content removed | — | `README-ZH.md`, `static/image/*` (logos, screenshots, QQ group, sponsor images), `scripts/star_history.py`, `scripts/fetch_star_count.py`, root `tests/` for star history, `backend/requirements.txt` |

## 4. Per-file measurements

### Backend application and scripts

| File | Status | Lines SM / up | Line ratio | Code-only ratio | Upstream defs kept | Upstream CJK lines |
|---|---|---:|---:|---:|---|---:|
| backend/app/__init__.py | inherited-modified | 84 / 80 | 0.66 | 0.90 | 4/4 | 19 |
| backend/app/api/__init__.py | inherited-modified | 20 / 14 | 0.76 | 0.80 | 0/0 | 1 |
| backend/app/api/analytics.py | new-in-SociMorrow | 166 / - | - | - | - | - |
| backend/app/api/graph.py | inherited-modified | 1006 / 963 | 0.86 | 0.91 | 25/25, +2 new | 80 |
| backend/app/api/guards.py | new-in-SociMorrow | 168 / - | - | - | - | - |
| backend/app/api/report.py | inherited-modified | 1095 / 1139 | 0.82 | 0.88 | 20/20, +1 new | 115 |
| backend/app/api/simulation.py | inherited-modified | 2858 / 2878 | 0.77 | 0.90 | 37/37, +3 new | 419 |
| backend/app/config.py | inherited-modified | 108 / 76 | 0.57 | 0.76 | 2/2 | 20 |
| backend/app/models/__init__.py | inherited-modified | 9 / 9 | 0.89 | 1.00 | 0/0 | 1 |
| backend/app/models/project.py | inherited-modified | 331 / 320 | 0.80 | 0.92 | 20/20 | 50 |
| backend/app/models/task.py | inherited-modified | 254 / 186 | 0.68 | 0.78 | 12/12, +3 new | 35 |
| backend/app/runtime.py | new-in-SociMorrow | 19 / - | - | - | - | - |
| backend/app/security.py | new-in-SociMorrow | 149 / - | - | - | - | - |
| backend/app/services/__init__.py | inherited-modified | 71 / 73 | 0.97 | 0.83 | 0/0 | 1 |
| backend/app/services/analytics/__init__.py | new-in-SociMorrow | 1 / - | - | - | - | - |
| backend/app/services/analytics/compare.py | new-in-SociMorrow | 123 / - | - | - | - | - |
| backend/app/services/analytics/data.py | new-in-SociMorrow | 133 / - | - | - | - | - |
| backend/app/services/analytics/evolution.py | new-in-SociMorrow | 136 / - | - | - | - | - |
| backend/app/services/analytics/exports.py | new-in-SociMorrow | 133 / - | - | - | - | - |
| backend/app/services/analytics/fork.py | new-in-SociMorrow | 129 / - | - | - | - | - |
| backend/app/services/analytics/limitations.py | new-in-SociMorrow | 121 / - | - | - | - | - |
| backend/app/services/analytics/manifest.py | new-in-SociMorrow | 190 / - | - | - | - | - |
| backend/app/services/analytics/report.py | new-in-SociMorrow | 79 / - | - | - | - | - |
| backend/app/services/analytics/sentiment.py | new-in-SociMorrow | 251 / - | - | - | - | - |
| backend/app/services/analytics/usage.py | new-in-SociMorrow | 178 / - | - | - | - | - |
| backend/app/services/graph_builder.py | inherited-modified | 884 / 879 | 0.92 | 0.99 | 22/22 | 58 |
| backend/app/services/oasis_profile_generator.py | inherited-modified | 1262 / 1248 | 0.73 | 0.94 | 35/35 | 308 |
| backend/app/services/ontology_generator.py | inherited-modified | 732 / 732 | 0.78 | 1.00 | 15/15 | 159 |
| backend/app/services/reconcile.py | new-in-SociMorrow | 143 / - | - | - | - | - |
| backend/app/services/report_agent.py | inherited-modified | 2693 / 2619 | 0.73 | 0.93 | 67/67, +7 new | 614 |
| backend/app/services/simulation_config_generator.py | inherited-modified | 1015 / 993 | 0.73 | 0.96 | 25/25 | 247 |
| backend/app/services/simulation_ipc.py | inherited-modified | 291 / 394 | 0.64 | 0.74 | 13/21 | 72 |
| backend/app/services/simulation_manager.py | inherited-modified | 607 / 564 | 0.72 | 0.88 | 19/19, +3 new | 84 |
| backend/app/services/simulation_runner.py | inherited-modified | 2383 / 2033 | 0.71 | 0.84 | 38/38, +13 new | 329 |
| backend/app/services/text_processor.py | inherited-modified | 71 / 71 | 0.76 | 1.00 | 5/5 | 17 |
| backend/app/services/zep_entity_reader.py | inherited-modified | 446 / 446 | 0.83 | 1.00 | 13/13 | 77 |
| backend/app/services/zep_graph_memory_updater.py | inherited-modified | 791 / 791 | 0.81 | 1.00 | 39/39 | 148 |
| backend/app/services/zep_tools.py | inherited-modified | 1736 / 1734 | 0.76 | 0.98 | 37/37 | 406 |
| backend/app/utils/__init__.py | inherited-modified | 10 / 10 | 0.90 | 1.00 | 0/0 | 1 |
| backend/app/utils/atomic_write.py | new-in-SociMorrow | 31 / - | - | - | - | - |
| backend/app/utils/errors.py | new-in-SociMorrow | 57 / - | - | - | - | - |
| backend/app/utils/file_parser.py | inherited-modified | 237 / 203 | 0.73 | 0.88 | 9/9, +2 new | 41 |
| backend/app/utils/ids.py | new-in-SociMorrow | 49 / - | - | - | - | - |
| backend/app/utils/llm_client.py | inherited-modified | 299 / 290 | 0.92 | 0.98 | 10/10, +1 new | 16 |
| backend/app/utils/llm_retry.py | new-in-SociMorrow | 23 / - | - | - | - | - |
| backend/app/utils/locale.py | inherited-modified | 69 / 69 | 0.90 | 1.00 | 4/4 | 1 |
| backend/app/utils/logger.py | inherited-modified | 126 / 126 | 0.79 | 1.00 | 8/8 | 24 |
| backend/app/utils/ontology.py | inherited-unchanged | 103 / 103 | 1.00 | 1.00 | 3/3 | 0 |
| backend/app/utils/openai_chat_compat.py | inherited-unchanged | 101 / 101 | 1.00 | 1.00 | 3/3 | 0 |
| backend/app/utils/process.py | new-in-SociMorrow | 99 / - | - | - | - | - |
| backend/app/utils/rate_limit.py | new-in-SociMorrow | 57 / - | - | - | - | - |
| backend/app/utils/retry.py | removed | - / 238 | - | - | - | - |
| backend/app/utils/usage.py | new-in-SociMorrow | 174 / - | - | - | - | - |
| backend/app/utils/zep.py | inherited-modified | 169 / 162 | 0.95 | 0.96 | 8/8 | 1 |
| backend/app/utils/zep_lifecycle.py | inherited-unchanged | 51 / 51 | 1.00 | 1.00 | 4/4 | 0 |
| backend/app/utils/zep_paging.py | inherited-unchanged | 160 / 160 | 0.99 | 1.00 | 5/5 | 0 |
| backend/scripts/action_logger.py | inherited-modified | 197 / 305 | 0.65 | 0.79 | 17/19 | 34 |
| backend/scripts/ipc_wait.py | new-in-SociMorrow | 52 / - | - | - | - | - |
| backend/scripts/run_parallel_simulation.py | inherited-modified | 1785 / 1699 | 0.78 | 0.94 | 33/33, +3 new | 306 |
| backend/scripts/run_reddit_simulation.py | removed | - / 769 | - | - | - | - |
| backend/scripts/run_twitter_simulation.py | removed | - / 780 | - | - | - | - |
| backend/scripts/test_profile_format.py | inherited-modified | 166 / 166 | 0.78 | 1.00 | 2/2 | 35 |
| backend/scripts/validate_zep_cloud_integration.py | inherited-modified | 904 / 904 | 0.93 | 1.00 | 18/18 | 50 |

### Backend tests

| File | Status | Lines SM / up | Line ratio | Code-only ratio | Upstream defs kept | Upstream CJK lines |
|---|---|---:|---:|---:|---|---:|
| backend/tests/conftest.py | new-in-SociMorrow | 29 / - | - | - | - | - |
| backend/tests/test_analytics.py | new-in-SociMorrow | 563 / - | - | - | - | - |
| backend/tests/test_hardening.py | new-in-SociMorrow | 305 / - | - | - | - | - |
| backend/tests/test_llm_json_responses.py | inherited-unchanged | 259 / 259 | 1.00 | - | - | 0 |
| backend/tests/test_ontology_api_errors.py | inherited-unchanged | 70 / 70 | 1.00 | - | - | 0 |
| backend/tests/test_ontology_attributes.py | inherited-unchanged | 257 / 257 | 1.00 | - | - | 0 |
| backend/tests/test_ontology_generator.py | inherited-modified | 79 / 79 | 0.92 | - | - | 6 |
| backend/tests/test_openai_chat_compat.py | inherited-unchanged | 123 / 123 | 1.00 | - | - | 0 |
| backend/tests/test_path_traversal.py | new-in-SociMorrow | 77 / - | - | - | - | - |
| backend/tests/test_platform_profiles.py | inherited-unchanged | 55 / 55 | 0.98 | - | - | 1 |
| backend/tests/test_profile_field_normalization.py | inherited-modified | 76 / 76 | 0.78 | - | - | 17 |
| backend/tests/test_reliability.py | new-in-SociMorrow | 605 / - | - | - | - | - |
| backend/tests/test_report_tool_call_parsing.py | new-in-SociMorrow | 55 / - | - | - | - | - |
| backend/tests/test_report_tool_result_sanitizer.py | inherited-unchanged | 28 / 28 | 1.00 | - | - | 0 |
| backend/tests/test_security.py | new-in-SociMorrow | 37 / - | - | - | - | - |
| backend/tests/test_simulation_prepare_failure.py | inherited-modified | 102 / 102 | 0.97 | - | - | 2 |
| backend/tests/test_zep_cloud_contracts.py | inherited-unchanged | 501 / 501 | 1.00 | - | - | 0 |
| backend/tests/test_zep_cloud_validation_script.py | inherited-unchanged | 105 / 105 | 1.00 | - | - | 0 |
| backend/tests/test_zep_edge_paging.py | inherited-unchanged | 112 / 112 | 1.00 | - | - | 0 |
| backend/tests/test_zep_entity_reader_edges.py | inherited-unchanged | 44 / 44 | 1.00 | - | - | 0 |
| backend/tests/test_zep_graph_lifecycle.py | inherited-unchanged | 418 / 418 | 1.00 | - | - | 0 |
| backend/tests/test_zep_graph_memory_updater.py | inherited-unchanged | 237 / 237 | 0.99 | - | - | 0 |
| backend/tests/test_zep_report_barrier.py | inherited-unchanged | 297 / 297 | 1.00 | - | - | 0 |
| backend/tests/test_zep_retry_and_client.py | inherited-unchanged | 112 / 112 | 1.00 | - | - | 0 |
| backend/tests/test_zep_simulation_barrier.py | inherited-modified | 539 / 484 | 0.94 | - | - | 1 |

### Frontend, locales and frontend tests

| File | Status | Lines SM / up | Line ratio | Code-only ratio | Upstream defs kept | Upstream CJK lines |
|---|---|---:|---:|---:|---|---:|
| frontend/e2e/app.spec.js | new-in-SociMorrow | 201 / - | - | - | - | - |
| frontend/e2e/fixtures.json | new-in-SociMorrow | 13 / - | - | - | - | - |
| frontend/e2e/mock.js | new-in-SociMorrow | 70 / - | - | - | - | - |
| frontend/src/App.vue | inherited-modified | 24 / 47 | 0.54 | 0.59 | - | 4 |
| frontend/src/api/graph.js | inherited-modified | 66 / 66 | 0.80 | 1.00 | - | 10 |
| frontend/src/api/index.js | inherited-modified | 62 / 62 | 0.87 | 1.00 | - | 7 |
| frontend/src/api/report.js | inherited-modified | 43 / 51 | 0.66 | 0.91 | - | 8 |
| frontend/src/api/simulation.js | inherited-modified | 188 / 188 | 0.77 | 1.00 | - | 32 |
| frontend/src/components/ErrorBanner.vue | new-in-SociMorrow | 49 / - | - | - | - | - |
| frontend/src/components/GraphPanel.vue | inherited-modified | 1478 / 1423 | 0.83 | 0.89 | - | 84 |
| frontend/src/components/HistoryDatabase.vue | inherited-modified | 1386 / 1348 | 0.79 | 0.85 | - | 124 |
| frontend/src/components/LanguageSwitcher.vue | inherited-modified | 125 / 124 | 0.92 | 0.90 | - | 0 |
| frontend/src/components/Step1GraphBuild.vue | inherited-modified | 701 / 700 | 0.88 | 0.87 | - | 5 |
| frontend/src/components/Step2EnvSetup.vue | inherited-modified | 2661 / 2623 | 0.87 | 0.88 | - | 75 |
| frontend/src/components/Step3Simulation.vue | inherited-modified | 1328 / 1268 | 0.83 | 0.85 | - | 50 |
| frontend/src/components/Step4Report.vue | inherited-modified | 5145 / 5162 | 0.85 | 0.85 | - | 176 |
| frontend/src/components/Step5Interaction.vue | inherited-modified | 2571 / 2584 | 0.87 | 0.87 | - | 34 |
| frontend/src/i18n/index.js | inherited-modified | 27 / 27 | 0.93 | 1.00 | - | 0 |
| frontend/src/main.js | inherited-modified | 15 / 11 | 0.85 | 0.89 | - | 0 |
| frontend/src/router/index.js | inherited-modified | 60 / 52 | 0.84 | 0.85 | - | 0 |
| frontend/src/store/pendingUpload.js | inherited-modified | 33 / 33 | 0.94 | 1.00 | - | 2 |
| frontend/src/styles/theme.css | new-in-SociMorrow | 153 / - | - | - | - | - |
| frontend/src/utils/markdown.js | new-in-SociMorrow | 121 / - | - | - | - | - |
| frontend/src/utils/pollGuard.js | new-in-SociMorrow | 35 / - | - | - | - | - |
| frontend/src/utils/runState.js | new-in-SociMorrow | 7 / - | - | - | - | - |
| frontend/src/views/Home.vue | inherited-modified | 1140 / 953 | 0.72 | 0.74 | - | 43 |
| frontend/src/views/InteractionView.vue | inherited-modified | 383 / 355 | 0.88 | 0.88 | - | 6 |
| frontend/src/views/MainView.vue | inherited-modified | 586 / 554 | 0.91 | 0.90 | - | 4 |
| frontend/src/views/NotFound.vue | new-in-SociMorrow | 29 / - | - | - | - | - |
| frontend/src/views/Process.vue | removed | - / 2076 | - | - | - | - |
| frontend/src/views/ReportView.vue | inherited-modified | 355 / 353 | 0.92 | 0.92 | - | 6 |
| frontend/src/views/SimulationRunView.vue | inherited-modified | 456 / 452 | 0.90 | 0.92 | - | 18 |
| frontend/src/views/SimulationView.vue | inherited-modified | 441 / 439 | 0.90 | 0.93 | - | 22 |
| frontend/tests/benchmark.mjs | new-in-SociMorrow | 8 / - | - | - | - | - |
| frontend/tests/demo.test.mjs | new-in-SociMorrow | 24 / - | - | - | - | - |
| frontend/tests/markdown.test.mjs | new-in-SociMorrow | 42 / - | - | - | - | - |
| frontend/tests/polling.test.mjs | new-in-SociMorrow | 41 / - | - | - | - | - |
| locales/en.json | inherited-modified | 737 / 667 | 0.88 | - | - | 0 |
| locales/languages.json | inherited-modified | 6 / 30 | 0.33 | - | - | 2 |
| locales/zh.json | removed | - / 667 | - | - | - | - |

New-in-SociMorrow files outside these roots: `frontend/public/demo/{engine.mjs,app.mjs,index.html,style.css}` (88 lines, sandbox), `frontend/src/styles/theme.css`, `backend/serve.py`, `NOTICE`, `CHANGELOG.md`, `SECURITY.md`, `CONTRIBUTING.md`, `docs/features/analytics.md`, `docs/launch/*`.

## 5. Implications for the v1.0 independence goal

- Replacing the simulation core means replacing `scripts/run_parallel_simulation.py`, `simulation_runner.py`, `simulation_ipc.py` and `oasis_profile_generator.py`'s OASIS formats — the inherited execution path — not renaming them.
- Making Zep optional means introducing a local graph/memory store behind an interface used by `graph_builder.py`, `zep_entity_reader.py`, `zep_graph_memory_updater.py`, `zep_tools.py`, `report_agent.py` and `config.py:101` (currently mandatory).
- The frontend five-step workflow and the report agent are inherited and would remain so unless redesigned; an experiment-centred UI would be new work.
- AGPL-3.0, `NOTICE` and README attribution must stay regardless of how much is replaced, because inherited code remains in the tree and history.
