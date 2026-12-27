# Release readiness: SociMorrow v1.0.0

Assessed 2026-12-27. Branch `feature/independent-decision-lab`, HEAD `e34fe77`, [PR #12](https://github.com/zimiDev/socimorrow/pull/12).
CI evidence: [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) and [CodeQL 52076290294](https://github.com/zimiDev/socimorrow/actions/runs/52076290294), both successful on this commit. Test counts were read from the CI job logs.
PASS means the evidence listed was checked; it says nothing beyond that evidence.

## Native engine

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Event-driven engine: networks, influence, diffusion, interventions, budgets | PASS | `backend/app/engine`; `backend/tests/engine/` (47 test functions, e.g. `test_interventions_effects`, `test_governor_limits`); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), core job: 394 passed, 23 skipped (3.11 and 3.12; 24 skipped after the alert fixes) |  |
| Pause, resume, cancel, checkpoint, crash recovery | PASS | `test_pause_resume_matches_uninterrupted`, `test_crash_then_resume`, `ops/test_shutdown.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |
| Engine imports only stdlib, numpy and itself | PASS | `engine/test_isolation.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |

## Experiment domain and persistence

| Item | Status | Evidence | Notes |
|---|---|---|---|
| `/api/lab`: workspaces, experiments, scenarios, runs, clone/delete | PASS | `backend/app/lab`, `lab/test_offline_e2e.py`, `test_crud_clone_and_delete`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), core job: 394 passed, 23 skipped (3.11 and 3.12; 24 skipped after the alert fixes) |  |
| SQLite schema and versioned migrations | PASS | `lab/test_migrations.py` (7 functions); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | SQLite only. |
| Run queue, frozen design, stale results, exports | PASS | `lab/test_runs.py`, `test_csv_formula_injection`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Exports are built in memory. |
| Upgrade of a database holding real v1 data from an older deployment | UNVERIFIED | `test_upgrade_from_0001_keeps_data` covers the schema only | v1.0.0 is the first release with the lab database. |

## Providers and memory

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Provider layer: offline default, adapters, retries, budgets, structured output | PASS | `backend/app/providers`; `backend/tests/providers/` (41 functions, mock transports); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Mock-based; live status is in the last row of this file's "Real LLM provider tests". |
| SSRF guard and key handling | PASS | `providers/test_registry_ssrf.py`, `security/test_providers.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | DNS rebinding is an accepted risk (A1). |
| Agent memory backends | PASS | `engine/test_models.py::test_memory_backends_behave_alike`, `test_simulation_records_same_memories_in_both_backends`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Search is lexical, not semantic. |

## What-If

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Scenario branching, parameter sweeps, one-at-a-time sensitivity | PASS | `lab/test_offline_e2e.py::test_what_if_sweep_sensitivity_and_branching`, `engine/test_experiment.py::test_parameter_sweep`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | No interaction effects. |

## Decision Tournament

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Weighted sum, TOPSIS, thresholds, bootstrap stability, risk tail | PASS | `lab/test_analytics_math.py` (`test_weighted_sum_and_topsis_by_hand`, `test_bootstrap_is_seeded_and_reports_instability`, `test_risk_tail`); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Scores are relative to the compared scenarios and the user's weights. |
| Outdated tournaments flagged and not cited by reports | PASS | `test_reports_never_cite_an_outdated_tournament`, `test_tournaments_report_whether_they_are_outdated`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |

## Population designer

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Templates, distributions, preview, saved snapshot | PASS | `engine/test_population_network.py`, `lab/test_v1_gaps.py` histogram tests, `frontend/e2e/lab.spec.js` (population screen); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Populations are synthetic; demographics are labels no model equation reads. |

## Reproducibility

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Seeded rule-based runs give identical event-log hashes | PASS | `test_determinism_and_seed_sensitivity`, `engine/test_rng.py::test_frozen_vectors`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295); hashes identical across 3 repetitions per size in `docs/benchmarks/results.md` | Same inputs, engine version and platform. |
| Same hash after SIGTERM/SIGKILL recovery | PASS | `test_pause_and_resume_reproduce_the_uninterrupted_run`; manual check at `b6e9435` in `docs/audit/external-review.md` section 3 |  |
| Bit-identical results across platforms and library versions | UNVERIFIED | `docs/limitations.md`, Reproducibility | Not claimed. |
| LLM runs documented as nondeterministic | PASS | README, `docs/limitations.md`, `docs/providers.md`, `docs/benchmarks/results.md` | LLM runs are explicitly **not** reproducible. |

## Analytics and scientific integrity

| Item | Status | Evidence | Notes |
|---|---|---|---|
| t-based 95% CI, paired effects, Hedges' g | PASS | `lab/test_analytics_math.py`; SciPy cross-check in external review section 3; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | g uses seed-to-seed spread only (caveat shown, EXT-06). |
| Observed/heuristic/estimate labels; degenerate intervals flagged | PASS | `lab/test_review_fixes.py` (EXT-07, EXT-08), `test_negligible_support_is_marked`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |
| No forecasting claims | PASS | README line 26; `locales/en.json` disclaimer; `lab.spec.js` asserts it on 6 result screens (run, tournament, compare, dynamics, risk, report); no "predict" in `locales/en.json` |  |
| Offline provider cannot produce runs presented as LLM results | PASS | `test_llm_runs_are_refused_while_the_provider_is_offline`, e2e `language-model agents cannot be chosen while the provider is offline`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |
| Calibration or validation against real people | UNVERIFIED | `docs/limitations.md` | Not done and not claimed. |

## Frontend

| Item | Status | Evidence | Notes |
|---|---|---|---|
| 11 lab screens render, show loading/error/retry | PASS | `frontend/e2e/lab.spec.js`; mocked e2e 123 passed in [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | API is mocked. |
| No horizontal overflow at 390/768/1440/1920 on all 11 screens | PASS | `lab.spec.js` `fits <width>px`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Checks overflow, not visual quality. |
| Screenshot review at the four widths | UNVERIFIED | Local evidence, not in git: `/tmp/claude-1000/s/423203782374/scratchpad/lab-ui/shots/` | All 11 screens at 390 and 1440; only the dashboard at 768 and 1920. Only `dashboard-390.png` was opened for this report. |
| Unit tests and production build (Node 20, 22) | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295): 38 tests passed, 0 failed, 0 skipped |  |
| Flow against the real core backend | PASS | `frontend/e2e/lab-real.spec.js`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295): 1 passed, job fails on skips | One flow only. |
| Accessibility audit and browsers other than Chromium | UNVERIFIED | Playwright runs Desktop Chrome only |  |

## Legacy isolation

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Core install and default process exclude camel, oasis, zep_cloud, torch, fitz | PASS | `tests/test_core_isolation.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), core job: 394 passed, 23 skipped (3.11 and 3.12; 24 skipped after the alert fixes); import trace in `docs/audit/final-independence-report.md` section 4 (at `b6e9435`) | Six small inherited skeleton modules are still imported. |
| Legacy routes answer 503 when disabled | PASS | `test_legacy_routes_answer_503_when_disabled`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) |  |
| Legacy extra test suite | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), full job: 648 passed, 6 warnings | Tests with the extra installed, not a live run. |
| Live legacy run (LLM + Zep + OASIS) | UNVERIFIED | `docs/limitations.md`, Legacy pipeline | Optional and off by default. |

## Security

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Internal audit: 11 findings fixed (3 medium, 8 low) | PASS | `docs/security/audit-v1.md`; `backend/tests/security/` (35 functions); [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Audit base `6535ab0`; internal code review, frontend not covered. |
| Login, Host/Origin checks, login rate limit | PASS | `security/test_access.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | **Single operator, NOT multi-tenant.** HTTP Basic, no TLS in the app. |
| Dependency audits | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295): npm 0; pip-audit core none; legacy none beyond 19 ignored | Ignored advisories are in `.github/pip-audit-ignore.txt`. |
| CodeQL on the pull request | PASS | [CodeQL 52076290294](https://github.com/zimiDev/socimorrow/actions/runs/52076290294) success | PR analysis is diff-informed: it reports on changed lines, not the whole tree. |
| Penetration test of a deployed instance | UNVERIFIED | `docs/security/audit-v1.md`, Scope | Not done. |

## Code-scanning alerts on main (legacy)

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Triage of 39 open alerts on `refs/heads/main` | PASS | `docs/security/audit-v1.md` section "Code scanning alerts on legacy modules, 2026-12-27"; `backend/tests/test_code_scanning.py` | All 39 triaged and fixed on this branch: 13 `py/path-injection` not exploitable (id guards and `safe_id_path`) but rewritten to the recognised sanitiser pattern; 1 clear-text logging and 10 of 23 stack-trace exposures were real (limited) and are fixed; `js/redos` and `js/identity-replacement` fixed. Closure on `main` is confirmed by the CodeQL scan after merge. |

## Benchmarks

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Engine at 100/500/1000/5000/10000 agents | PASS | `docs/benchmarks/results.md`, `backend/benchmarks/results/engine.json` | One busy laptop; measured at `bf76ce3` with uncommitted files listed in the JSON, not re-run at `e34fe77`. 10000 agents exceeds the default server limit of 5000. |
| Experiment, API, database, startup, frontend build figures | PASS | Same doc; checked against JSON in external review (EXT-01) | Measured at earlier commits. |
| Concurrent API load, process parallelism, container performance | UNVERIFIED | `docs/benchmarks/results.md`, Not measured |  |

## Testing (counts)

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Backend core: 394 passed, 23 skipped | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) job logs | Skips are legacy tests. |
| Backend full with legacy: 648 passed (672 after the alert fixes, local) | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) job log |  |
| Frontend unit: 38 passed | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) job log |  |
| Mocked e2e: 123 passed; real e2e: 1 passed | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) job logs | Not re-run locally for this report. |

## CI/CD

| Item | Status | Evidence | Notes |
|---|---|---|---|
| PR #12: all 13 checks pass on `e34fe77`; mergeable, CLEAN | PASS | `gh pr checks 12`, `gh pr view 12`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), [CodeQL 52076290294](https://github.com/zimiDev/socimorrow/actions/runs/52076290294) | The PR is still a **draft**; branch is 24 ahead, 0 behind `main`. |
| Release workflow (`release.yml`: tarball and SHA256SUMS) | UNVERIFIED | `.github/workflows/release.yml` | Has never run (not on `main`); first run is the `v1.0.0` tag. |
| Image publish to GHCR (`docker-image.yml`) | UNVERIFIED | Runs for v0.1.0 to v0.1.2 failed to start (billing lock), e.g. [51947985440](https://github.com/zimiDev/socimorrow/actions/runs/51947985440) | No image has been published by it; watch the tag run. |

## Deployment

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Docker amd64 build and smoke test (health, ready, UI, offline experiment, SIGTERM) | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295), Docker job; `.github/scripts/smoke-test.sh` | linux/amd64 only. |
| Compose up of the final release | UNVERIFIED | `docker-compose.yml`, `docs/ci/status.md` | Not run for this release. |
| Clean-environment source install and build | PASS | [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295): fresh runners, `uv sync --frozen`, `npm ci`, tests and build | Not the documented `npm run setup` path on an end-user machine. |
| Install from the release archive; reverse proxy/TLS; backup/restore | UNVERIFIED | `docs/deployment.md` | Documented, no execution evidence. |

## Public demo

| Item | Status | Evidence | Notes |
|---|---|---|---|
| v1 demo published on GitHub Pages | PASS | [Publish interactive demo](https://github.com/zimiDev/socimorrow/actions/runs/52078322322) on `main` after the merge; https://zimidev.github.io/socimorrow/ serves the v1 Decision Lab demo (title "SociMorrow — Interactive demo", Decision Tournament step) | Checked 2026-12-27 after merge. |
| v1 demo code and engine parity tests | PASS | `frontend/public/demo/`, `frontend/tests/demo*.mjs`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) (`npm test`) | Parity holds for fixtures, not necessarily every seed. |

## Open-source repository docs

| Item | Status | Evidence | Notes |
|---|---|---|---|
| README, CHANGELOG, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, ROADMAP | PASS | Files at repository root | CHANGELOG `[1.0.0]` dated 2026-12-27. |
| Issue forms and PR template | PASS | `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md` |  |
| Architecture and API docs | PASS | `docs/architecture/`, `docs/engine/api.md`, `docs/lab/api.md`, `docs/lab/methodology.md` | Presence checked; not re-reviewed line by line. |
| Relative links in tracked Markdown | PASS | Script over `git ls-files '*.md'`: 31 files, 103 relative links, 0 broken | External URLs and anchors not checked. |

## Independence and attribution

| Item | Status | Evidence | Notes |
|---|---|---|---|
| Default runtime is new code | PASS | `docs/audit/final-independence-report.md` (at `b6e9435`) | The legacy pipeline and frontend shell remain inherited. No authorship percentage is claimed. |
| LICENSE (AGPL-3.0), NOTICE, README attribution | PASS | `LICENSE`, `NOTICE`, README "Legacy integration and attribution" |  |
| Git history not rewritten | PASS | `git log --reverse` starts at `8473b0e` (2026-12-25) |  |
| AGPL section 13 source link in the UI | PASS | e2e `lab and legacy pages link to the source code`, `test_meta_offers_the_source`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | The independence report section 7 predates this fix. |

## External review status (docs/audit/external-review.md)

| Item | Status | Evidence | Notes |
|---|---|---|---|
| EXT-01: engine table matches raw JSON | PASS | `engine.json` and `results.md` committed; 100-agent row spot-checked | Fixed. |
| EXT-02: provider-testing statements consistent | PASS | `docs/providers.md`, `docs/limitations.md`, CHANGELOG | Fixed. |
| EXT-03: LLM policy refused while offline | PASS | `lab/test_runs.py` offline tests; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-04: source-code link (AGPL) | PASS | `test_meta_offers_the_source`, e2e source link; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-05: legacy forecasting wording | PASS | No "predict" in `locales/en.json` | Fixed. |
| EXT-06: Hedges' g caveat | PASS | `test_results_carry_the_flags_and_the_effect_size_caveat`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-07: interval tagged as estimate | PASS | `lab/test_review_fixes.py`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-08: zero-variation flag | PASS | `test_intervals_are_estimates_and_equal_replicates_are_flagged`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-09: oversized seed message | PASS | `test_oversized_seed_names_the_allowed_range`; [CI 52076290295](https://github.com/zimiDev/socimorrow/actions/runs/52076290295) | Fixed. |
| EXT-10: code-scanning alerts on `main` | PASS | See the alerts row above | Fixed on this branch; closure confirmed by the post-merge scan. |
| EXT-11: example hypothesis labels | PASS | `docs/examples/README.md`; `test_negligible_support_is_marked` | Fixed in review. |
| EXT-12: NOTICE engine statement | PASS | `NOTICE` | Fixed in review. |
| EXT-13: CI status doc | PASS | `docs/ci/status.md` | Fixed in review; it reports counts at `b6e9435`, older than the ones here. |

## Real LLM provider tests

| Item | Status | Evidence | Notes |
|---|---|---|---|
| OpenAI-compatible adapter against a real server | PASS | `docs/benchmarks/results.md`, `llm.json`: 30 requests to Gemini's compatible endpoint, 17 ok, 12 x 429, 1 x 503 | One 12-agent, 4-tick sample; not a test of OpenAI itself or of model quality. |
| OpenAI (api.openai.com) | UNVERIFIED | No run |  |
| Anthropic | UNVERIFIED | Mocks only |  |
| Gemini native adapter | UNVERIFIED | Mocks only |  |
| Ollama | UNVERIFIED | Mocks only |  |

## Summary

| Status | Count |
|---|---:|
| PASS | 65 |
| FAIL | 0 |
| UNVERIFIED | 16 |
| BLOCKED | 0 |
| Total | 81 |

## Release decision

**Ready to merge and tag v1.0.0: no item is FAIL.** Before tagging: mark PR #12 ready (it is a draft), and set the `[1.0.0]` date in the CHANGELOG (that edit needs its own passing CI).

What remains open, and why it does not block:

- **Publication steps that can only run after merge or tag** (release workflow, GHCR image, public demo, which is BLOCKED). Check all three after tagging; do not announce the demo, image or archive until they succeed. The earlier image runs never started, so expect the first image publish to need attention.
- **Deployment of the final release** (Compose, release archive, proxy, backup/restore). The container itself builds and passes a smoke test; the release notes state the gap.
- **Code-scanning alerts on `main`.** All 39 were triaged and fixed on this branch (see the security audit); the post-merge CodeQL scan on `main` confirms closure.
- **Real providers** other than one OpenAI-compatible sample. The default is offline and needs none.
- **Scientific and coverage limits** (no calibration, no cross-platform bit-identity, no penetration test, no accessibility or cross-browser audit, partial screenshot set, performance not measured under load). None is claimed by the release.

## After merge (2026-12-27)

PR #12 merged as `bf32e60`; tag `v1.0.0`. On `main` and the tag: [CI](https://github.com/zimiDev/socimorrow/actions/runs/52078322383), [CodeQL](https://github.com/zimiDev/socimorrow/actions/runs/52078322295) (0 open code-scanning alerts on `main` afterwards), [Release v1.0.0](https://github.com/zimiDev/socimorrow/actions/runs/52078338041) (assets `socimorrow-v1.0.0.tar.gz`, `SHA256SUMS`), [Docker image](https://github.com/zimiDev/socimorrow/actions/runs/52078337996) and [Pages demo](https://github.com/zimiDev/socimorrow/actions/runs/52078322322) all succeeded. Release: https://github.com/zimiDev/socimorrow/releases/tag/v1.0.0

## Proposed release notes

Derived from the CHANGELOG `[1.0.0]` section.

> ### SociMorrow v1.0.0: an AI Decision Lab with its own simulation engine
>
> Results come from synthetic, uncalibrated models. They are not forecasts of real opinion.
>
> **Added**
> - Native multi-agent engine: seeded randomness, four network types, synthetic populations, rule-based behaviour, interventions, budgets, pause/resume/cancel, checkpoints and crash recovery.
> - Decision Lab with `/api/lab` and SQLite storage: experiments, hypotheses, populations, scenarios and replicated runs, with a new web UI.
> - What-If branching, sweeps and one-at-a-time sensitivity; a Decision Tournament (weighted sum, TOPSIS, bootstrap rank stability).
> - 95% confidence intervals, Hedges' g, evidence-linked reports, templates and zip/JSON/CSV exports.
> - Providers: offline (default), OpenAI-compatible, Anthropic, Gemini and Ollama, with budgets and usage tracking.
> - `/health`, `/ready`, optional JSON logs and graceful shutdown.
>
> **Changed**
> - The MiroFish-derived document pipeline is now optional (`legacy` extra and `SOCIMORROW_ENABLE_LEGACY=true`) and its UI is under `/legacy`. The core install needs no LLM or Zep keys and no torch.
> - Docker builds the core by default and is amd64-only; `requirements*.txt` files are removed.
>
> **Security**
> - Internal audit of the engine, lab, providers and API; 11 findings fixed. Hardening of ids, paths, errors, rendering, hosts, rate limits and uploads.
> - SociMorrow is a single-operator application, not multi-tenant. Serve it behind HTTPS.
>
> **Known limitations**
> - Rule-based runs are reproducible for the same inputs, engine version and platform; language-model runs are not.
> - Only the OpenAI-compatible adapter has met a real server, in one small run against Gemini's compatible endpoint. Anthropic, native Gemini and Ollama are tested against mocks only.
> - SQLite only. Deployment of this release has not been verified beyond the CI container smoke test.
> - Code-scanning alerts in the inherited legacy code are still to be triaged.
>
> SociMorrow began as a fork of MiroFish by the MiroFish Team; the optional pipeline uses OASIS by CAMEL-AI. License: AGPL-3.0.
