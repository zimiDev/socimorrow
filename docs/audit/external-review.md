# External review (v1.0.0)

Status: hostile review of branch `feature/independent-decision-lab` at `b6e9435` (PR #12),
2026-12-27, from four points of view: a scientist, a security engineer, an open-source maintainer
and an end user. Everything below was exercised or read, not assumed. Findings that were small doc
errors were fixed during the review and are marked so; everything else is open.

## 1. What was done

| Activity | How |
|---|---|
| Ran the core app | separate git worktree at `b6e9435`; core environment only (no `legacy` extra); `python run.py` on `127.0.0.1:4195`; temporary `SOCIMORROW_DATA_DIR`; test-only `SOCIMORROW_USERNAME`/`SOCIMORROW_PASSWORD`; `LLM_API_KEY`/`ZEP_API_KEY` unset; no `.env` |
| API | created workspaces and experiments (template and custom), ran replicated runs (rule and `llm` with the offline provider), compare, tournament, report (JSON and Markdown), export, events; about 40 malformed or hostile requests |
| Crash recovery | SIGTERM and, separately, SIGKILL during 400-tick runs; restart; compared `log_hash` with uninterrupted reruns of the same seeds |
| Worked examples | `docs/examples/run_example.py` for all three specs against the running server |
| Statistics | `t_quantile`, `describe` and `hedges_g` from `app/lab/analytics.py` against SciPy (`venv-test`); recomputed the CIs and g of a live `/compare` response |
| Tests | core `388 passed, 23 skipped`; with legacy `642 passed` (local, worktree); PR #12 checks at `b6e9435`: all pass (core 388/23, legacy 642, mocked E2E 121, real E2E 1, Docker smoke, CodeQL) |
| Claims | README, CHANGELOG, `docs/limitations.md`, `docs/lab/methodology.md`, `docs/examples/README.md`, `docs/ci/status.md`, `docs/benchmarks/results.md` vs `backend/benchmarks/results/*.json`, NOTICE, link check over all Markdown files |
| UI | screenshots of all 13 lab pages at 1440 and 390 px (`lab-ui/shots`, generated from real-backend fixtures); lab views and locale strings read |

Not done: a penetration test, a review of the frontend beyond the files named, a Docker run
(no daemon; relied on the PR's Docker smoke job), any real provider call, any legacy pipeline run.

## 2. Findings

Severity: **critical** = wrong results or compromise by default; **high** = a published claim
or safeguard that does not hold; **medium** = misleading to a careful user, or a compliance gap;
**low** = polish, consistency, hardening.

No critical or high findings.

| ID | Sev. | Area | Finding and evidence | Recommendation | Status |
|---|---|---|---|---|---|
| EXT-01 | medium | Docs / benchmarks | The engine table in `docs/benchmarks/results.md:24-37` (e.g. 1000 agents 0.773 s, 10000 agents 8.727 s, "measured 06:44 UTC at `1a69012`, load 3.13") is not backed by the raw file it cites. `backend/benchmarks/results/engine.json` is now a run at `51dc3f5`, 06:47:39 UTC, load 7.36 at start and 9.1 at end, with medians 0.200 / 0.673 / 1.320 / 6.377 / 15.908 s (100 to 10000 agents), about 2x slower. Events, agent steps and "identical log hash" agree. The section already notes that an earlier raw file was overwritten once. Engine numbers are being re-measured, so this is expected to change. Both the doc and all JSON files are untracked (not in `b6e9435`). | Re-measure under low load, write the table from the final `engine.json`, and commit doc and raw files together. Every other section (experiment, checkpoint fix, API, database, startup, LLM, frontend build) matched its JSON exactly, including the derived values (KiB per run, MiB per event file, "p99 = slowest sample when n < 100", ~20% and ~55% variation). | open (re-measurement in progress) |
| EXT-02 | medium | Docs / providers | The repository says no adapter has met a real server: `README.md:74` and `:129`, `docs/limitations.md:40-41` ("none has been run against a real OpenAI, Anthropic, Gemini or Ollama server"), `docs/providers.md:22`, `CHANGELOG.md:60`. The new `docs/benchmarks/results.md` "Real language model" section and `llm.json` record 30 real HTTP requests through the `openai` (OpenAI-compatible) adapter to `generativelanguage.googleapis.com` with `gemini-2.5-flash` (17 x 200, 12 x 429, 1 x 503; fallbacks counted correctly). Once the benchmark doc is committed the two statements contradict each other. | When the benchmarks land, say precisely: the OpenAI-compatible adapter was run once, at 12 agents and 4 ticks, against Gemini's OpenAI-compatible endpoint; the Anthropic and Ollama adapters and the dedicated `gemini` adapter class (`providers/gemini.py`, a thin subclass) only against mocks. Not fixed here because the cited doc is not committed yet. | open |
| EXT-03 | medium | Science / UI honesty | With the default `offline` provider active, the run form still offers "Language model (configured provider)" (`frontend/src/views/lab/MonitorView.vue:10`, `locales/en.json` `lab.run.llm`), and the API accepts `{"agent_policy": "llm"}` (202). Such runs complete with placeholder decisions: a 300-agent, 12-tick run recorded 1000 "LLM calls" (the `LAB_MAX_LLM_CALLS` budget), 133 budget fallbacks, events with `"generated_by": "llm:offline"` and text `"[offline heuristic] neutral placeholder for text"`. Nothing in the run list, compare view or report (`app/lab/report.py` mentions offline only for the narrative, line 180) tells the reader that "llm" results came from placeholders. | Refuse `agent_policy: "llm"` while the active provider is `offline` (409 with a clear message), or require an explicit test flag and label such runs "offline placeholder" in compare, tournament and report. Disable the option in the UI when `/providers` reports `active: offline`. | open |
| EXT-04 | medium | Licence (AGPL) | AGPL-3.0 section 13 requires a modified version offered over a network to prominently offer its users the Corresponding Source. The lab shell (`frontend/src/views/lab/LabShell.vue`) and the legacy views contain no source or licence link (`grep github\|AGPL` over `frontend/src/**/*.vue`: no matches). Upstream had one (`MiroFish frontend/src/views/Home.vue:8`, GitHub link); only the static demo links to the repository (`frontend/public/demo/index.html:15,155`). Relevant to anyone who deploys SociMorrow for other users (Docker, reverse proxy). | Add a persistent footer or header link "Source code (AGPL-3.0)" pointing to the repository (ideally the deployed tag or commit, configurable for forks), and mention section 13 in `docs/deployment.md`. | open |
| EXT-05 | medium | Science / UI copy | The legacy UI, built into the default bundle and served at `/legacy` even with the backend pipeline off, still frames the tool as forecasting: `locales/en.json:60` "An AI analyst writes the prediction report.", `:69` placeholder "Predict how [who] will react to [what] over [time period]…", `:76` onward four example questions starting "Predict …", plus `home.promptGuide` and `home.unclearWarning` ("This doesn't look like a prediction question"). README says "It is **not** a forecasting tool". | Rephrase to exploratory wording ("Explore how … might react in the simulation", "simulation report"), and make the unclear-question check not demand a prediction. | open |
| EXT-06 | medium | Science / effect sizes | Hedges' g is computed correctly (matches SciPy-based recomputation to 1e-15) but is standardised by the between-seed SD only, which is very small, so g looks large for negligible differences: in the compare screenshot "Broad announcement" has difference 0.0045 on a -1..1 scale and g = 1.79; in a live run, difference 0.0043 gave g = 0.74. The compare table shows g in its own column without a caveat (`frontend/src/views/lab/CompareView.vue:19,24`); the caveat exists only in `docs/lab/methodology.md` ("It ignores the pairing; read it with the paired interval"). Readers used to Cohen's small/medium/large will overread it. | Add a column tooltip or footnote: "g uses seed-to-seed spread only; it says nothing about practical size". Consider showing g only on demand, or next to the practical-threshold verdict. | open |
| EXT-07 | low | Science / labels | Metric groups are tagged with the metric's kind, and the CI travels inside that group: `/compare` returns `metrics.mean_opinion = {mean, sd, ci95, kind: "observed"}`, and the UI shows "OBSERVED" next to `-0.0269 [-0.03025, -0.02355]` (compare screenshot, "All metrics" table). Methodology defines intervals as `estimate`. | Tag the interval as `estimate` (separate `ci_kind`, as `dynamics` already does), or label the cell "observed mean, estimated CI". | open |
| EXT-08 | low | Science / degenerate CI | When all replicates are equal, `describe` returns `sd = 0` and a zero-width CI `[m, m]` that reads as certainty. Observed in `llm.json`: the two rule-based runs (seeds 0 and 1, 12 agents, 4 ticks, no posts) both end at `final_mean_opinion` 0.017489524127507445. `hedges_g` already returns None without spread. | Flag "no between-seed variation in these runs" instead of printing a zero-width interval. | open |
| EXT-09 | low | API errors | An integer `base_seed` larger than 64 bits returns `400 "body: numbers must be finite and structures shallow"`, which is true of NaN but misleading for a big integer (`POST /api/lab/experiments` with `base_seed: 123456789012345678901234567890`). All other bad inputs got precise messages. | Say "number out of range" for oversized integers. | open |
| EXT-10 | low | Security / code scanning | 39 code-scanning alerts are open on the default branch (`gh api .../code-scanning/alerts?state=open`): mostly `py/path-injection` in legacy modules (`api/simulation.py`, `services/report_agent.py`, `models/task.py`), plus `js/redos` at `frontend/src/utils/markdown.js:95` (used by the lab `ReportView`) and `js/identity-replacement` at `Step4Report.vue:823`. None is open on the PR ref. A quick probe of the `markdown.js:95` pattern with 8,000 list items rendered in 12 ms, and HTML in input was escaped. | After merge, triage the alerts on `main`: dismiss with a written reason where the id/path validation already contains the input, fix the rest. | open |
| EXT-11 | low | Docs / examples | `docs/examples/README.md` labelled four hypotheses plain *supported*; the code (and CHANGELOG "Added") now reports *supported (below practical threshold)* for differences under the 0.02 threshold. Re-running all three specs at `b6e9435` printed exactly that, with the same numbers as the recorded tables. | — | fixed in review |
| EXT-12 | low | Attribution | `NOTICE` said "The simulation engine is OASIS by CAMEL-AI", which has been false for the default runtime since v1. | Reworded: OASIS is used by the optional legacy pipeline; the default lab uses SociMorrow's own engine. Credit kept. | fixed in review |
| EXT-13 | low | Docs / CI status | `docs/ci/status.md` stated that after `51dc3f5` "neither those changes nor any later commit has run", and that CodeQL failed, while its own summary and `gh pr checks 12` show all checks, CodeQL included, passing at `b6e9435`. | Added the `b6e9435` result with CI test counts (core 388/23, legacy 642, mocked E2E 121, real E2E 1). | fixed in review |

## 3. Claims that held up

| Claim | Evidence |
|---|---|
| Runs offline with no API key; legacy off by default | core env, no keys: `/api/lab/*` 200; `/api/graph/...` 503 "legacy pipeline disabled"; no camel/oasis/zep/torch/fitz importable or imported ([independence report](final-independence-report.md), section 4) |
| Rule-based runs are reproducible, also after pause/resume or crash recovery | SIGTERM at tick ~135 of 400: "run ... kept for the next start", restart "3 run(s) requeued", final `log_hash` identical to uninterrupted reruns for all three scenarios. Same after SIGKILL (recovery from checkpoint). Worked-example tables reproduced to the last printed digit on a different day and engine version string |
| 95% CI from Student t; paired effects; Hedges' g with small-sample correction | `t_quantile(0.975, df)` vs SciPy: abs. error <= 1.6e-12 for df 1-100, 8e-8 at df 1000; also p = 0.9 and 0.995. `describe` CI equals `scipy.stats.t.interval`. Live `/compare`: scenario CI, paired-difference CI and g equal SciPy/NumPy recomputation (differences ~1e-13). The correction `1 - 3/(4(n1+n2)-9)` is the standard approximation of J with df = n1+n2-2 |
| No forecasting claims in the lab | banner "Synthetic simulation — not a forecast of real-world opinion" on every lab page (screenshots); report starts with the disclaimer and ends with six limitations; hypotheses below the practical threshold are marked so; tournament lists weak replicates and uncertain winners as counterarguments. Legacy UI is the exception (EXT-05) |
| LLM nondeterminism stated | README, methodology, limitations, benchmark doc, `llm.json` note |
| Synthetic labels | population notice in UI and report ("consumers: 300 synthetic agents ...") |
| Input validation | every malformed request got 400/404/413 with a precise message: unknown fields, bool/float/negative/huge replicates, ticks 0 and 100000, NaN, out-of-bounds and unknown parameters (`__class__`), non-object bodies, 300 KB body (413), 10k-character title, malformed and unknown ids, bad `limit`/`offset`/`cursor`, foreign `scenario_ids`, controlled parameters in sweeps, unknown provider name |
| Single-operator access control | no credentials or wrong password: 401; foreign `Host`: 403; foreign `Origin` on POST: 403; 11th failed login in 60 s: 429 (and the correct password is then also refused for the window, as documented in `docs/security/audit-v1.md` A3); CSP, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` set; HTML in titles is stored raw and escaped on render (`renderMarkdown` turned `<img onerror>` and `**<script>**` into text) |
| State rules | pause/cancel of a completed run: 409; experiment deletion removed its event files |
| Provider keys never accepted over the API | `GET /providers`: "server environment only; keys cannot be submitted over the API"; no secrets in the response |
| Benchmark numbers (except engine) | checked field by field against the JSON (EXT-01) |
| Licence and attribution files | LICENSE unchanged AGPL-3.0; NOTICE credits MiroFish and OASIS; README attribution section; `pyproject.toml` authors include "MiroFish Team" |
| Links | 111 relative links in 47 Markdown files: none broken |
| Test counts | local and CI counts agree (core 388 passed, 23 skipped; legacy 642) |

## 4. Reviewer's notes by role

* **Scientist.** The statistics are implemented correctly and described honestly, and the
  practical-threshold label is a good guard. The remaining risks are presentational: a
  "language model" run that used placeholders (EXT-03), a standardised effect size that inflates
  seed noise (EXT-06), and a few labels (EXT-07, EXT-08). The worked examples are commendably
  self-critical ("the discount's effect largely restates that assumption").
* **Security engineer.** Input handling is strict and consistent; auth, host and origin checks,
  rate limiting and crash recovery behaved as documented. The open items are licence/compliance
  (EXT-04) and alert hygiene on `main` (EXT-10). Not tested: TLS proxy setups, DNS rebinding of
  provider hosts (documented as a limitation), concurrency races.
* **OSS maintainer.** Attribution is in order; NOTICE needed one correction (EXT-12). The
  benchmark and provider statements must be reconciled before release (EXT-01, EXT-02), and the
  untracked benchmark files must be committed with the doc that cites them.
* **End user.** The lab is usable without keys and the disclaimers are visible. The two things
  most likely to mislead are choosing "Language model" without a provider (EXT-03) and the legacy
  page asking for "predictions" (EXT-05).
