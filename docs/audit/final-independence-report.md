# Final independence report (v1.0.0)

Status: independent review of branch `feature/independent-decision-lab` at `b6e9435`
(PR #12), 2026-12-27. It repeats the measurement of [upstream-comparison.md](upstream-comparison.md)
on the current tree and reports what is new, what is inherited, and what the default install
actually loads. Factual observations only.

## 1. Bottom line

* **The default runtime is new code.** The native engine (`backend/app/engine`), the Decision Lab
  (`backend/app/lab`), the provider layer (`backend/app/providers`), `/api/lab`, health and
  lifecycle, and the lab web UI did not exist upstream. Measured against every upstream file,
  none of them shares program structure with upstream code beyond boilerplate (section 3).
* **The inherited MiroFish pipeline is still in the repository, largely unchanged, but optional.**
  35 shared backend Python files (23,045 lines) and 25 shared frontend files plus locales
  (20,480 lines) remain at their upstream paths. They are loaded only with the `legacy` extra and
  `SOCIMORROW_ENABLE_LEGACY=true`. Median code-only similarity of the shared non-test Python files
  is 0.94 (0.96 at the baseline).
* **The default process imports no camel, oasis, zep_cloud, torch or fitz** (import trace in
  section 4). It does import six small inherited modules from the application skeleton
  (`app/__init__.py`, `app/config.py`, `app/api/__init__.py`, `app/utils/__init__.py`,
  `app/utils/logger.py`, `app/utils/openai_chat_compat.py`), and the default frontend bundle
  still contains the upstream app shell, i18n setup and axios instance, plus the legacy views
  under `/legacy`.
* **Attribution is kept**: `LICENSE` (AGPL-3.0, unchanged), `NOTICE` (MiroFish Team credited,
  OASIS credited), README "Legacy integration and attribution", `pyproject.toml` authors list
  includes "MiroFish Team". Git history is not rewritten: it still starts with the squashed import
  `8473b0e` (2026-12-25).

This report does **not** state a percentage of original authorship. Text similarity is not
authorship, and line counts are not effort.

## 2. Method

Same scripts and parameters as the baseline (`upstream-comparison.md`, section 1), unchanged:

| Item | Value |
|---|---|
| SociMorrow | `b6e9435`, checked out as a separate git worktree (tracked files only) |
| Upstream | `666ghj/MiroFish` at `7657031` (the same clone as the baseline) |
| Line ratio | `difflib.SequenceMatcher(autojunk=False).ratio()` on raw lines |
| Code-only ratio (Python) | same, on `tokenize` logical lines with comments dropped and all string literals replaced by a placeholder |
| Normalised ratio (Vue/JS) | comments removed, strings and template text replaced (regex approximation) |
| Path mapping | 1:1 by path; files under the same path are "shared", others "new" or "removed" |

Added for this report, to check that "new" files really contain no upstream code (a 1:1 path
comparison cannot show code that was copied into a new file):

* **Best match against all upstream files**: for each new Python file, the highest code-only
  ratio against *any* upstream Python file; for each new Vue/JS file, the highest normalised ratio
  against any upstream Vue/JS file.
* **Verbatim long lines**: the share of a new file's stripped lines of 25 or more characters that
  occur verbatim anywhere in the upstream tree (`.py .vue .js .css .ts`).

Limits: ratios are per-file text overlap. They do not detect paraphrased or restructured logic,
ideas, algorithms or design taken from upstream, and a verbatim line can be boilerplate (imports,
`except` clauses). Path mapping is 1:1, so a moved file would count as new; section 3 checks for
that. The upstream clone is a later commit than the (unrecorded) fork point; see the baseline.

## 3. What is new

### 3.1 Production modules with no upstream counterpart

| Group | Files | Lines | Best code-only match vs any upstream file | Verbatim long lines in upstream |
|---|---:|---:|---:|---|
| `backend/app/engine/` | 19 | 2,176 | 0.15 max | 29 of 1,195, all imports and generic statements |
| `backend/app/lab/` | 12 | 3,146 | 0.13 max | 26 of 2,097, same kind |
| `backend/app/providers/` | 15 | 1,275 | 0.15 max | 24 of 726, same kind |
| `api/lab.py`, `health.py`, `lifecycle.py` | 3 | 616 | 0.13 max | 3 of 327 |
| Other core cross-cutting (`legacy.py`, `runtime.py`, `security.py`, `api/guards.py`, `utils/ids.py`, `utils/errors.py`, `utils/rate_limit.py`) | 7 | 643 | 0.17 max | boilerplate, e.g. `from flask_cors import CORS` |
| Frontend lab (`views/lab/*` 13 views, `components/lab/*` 10, `api/lab.js`, `api/labClient.js`, `utils/labData.js`, `useLoad.js`, `useWidth.js`, `runState.js`, `styles/lab.css`) | 30 | 2,275 | 0.20 max (normalised) | 11 of 1,433, all framework boilerplate (`import { useI18n } from 'vue-i18n'`, `const props = defineProps({`) |

Line counts are physical lines including comments. Every file in these groups is reported as
`new` by the path comparison, and no best match exceeds 0.20, so none of them is a moved or
renamed upstream file.

**One exception, outside these groups but used by them:** `frontend/src/utils/markdown.js`
(new path, 121 lines) is the upstream `renderMarkdown` function from
`Step4Report.vue` (upstream line 1874), extracted and hardened with HTML escaping in the Phase 2
security work. 42 of its 71 long lines occur verbatim upstream. The lab `ReportView.vue` imports
it. Whole-file similarity is low (0.13) only because the upstream file is 20 times larger.

Other new files that sit on the legacy side (they serve or wrap the inherited pipeline):
`services/analytics/*` (11 files), `services/reconcile.py`, `utils/usage.py`, `utils/process.py`,
`utils/atomic_write.py`, `utils/llm_retry.py`, `scripts/ipc_wait.py`: 18 files, 2,162 lines.

### 3.2 Tests

Backend and frontend tests: 64 new test files, 18 shared with upstream, of which 11 are still
byte-identical to upstream (14 at the baseline; mostly Zep contract tests).

## 4. What the default install imports

Command (core environment: `uv sync` without extras; no `.env`; `LLM_API_KEY` and `ZEP_API_KEY`
unset; temporary `SOCIMORROW_DATA_DIR`), from `backend/`:

```python
from app import create_app
app = create_app(); c = app.test_client()
c.get('/api/lab/templates')        # 200
c.get('/api/graph/project/list')   # 503 {"error": "legacy pipeline disabled"}
# then inspect sys.modules
```

Result:

| Check | Result |
|---|---|
| `camel`, `oasis`, `zep_cloud`, `torch`, `fitz`, `transformers` in `sys.modules` | **none** |
| Same packages installed in the core environment (`importlib.util.find_spec`) | **none** |
| Third-party top-level modules loaded | 21: flask and its dependencies (werkzeug, jinja2, click, itsdangerous, markupsafe, blinker), flask_cors, dotenv, numpy, openai and its dependencies (httpx, anyio, sniffio, idna, distro, pydantic, pydantic_core, annotated_types, typing_extensions, typing_inspection) |
| `app.*` modules loaded | 52: all of `app.engine`, `app.providers`, `app.lab` (`analytics`, `exports`, `models`, `report`, `templates`), `app.api.lab`, `app.legacy`, `app.security`, `app.runtime`, `app.config`, `app.utils.{errors, ids, logger, openai_chat_compat, rate_limit}` |
| Legacy route modules (`app.api.graph`, `simulation`, `report`, `analytics`, `app.services.*`) | not loaded |

`pydantic` is loaded by the `openai` client, not by the legacy pipeline.

Inherited files in the default import set (path present upstream; code-only ratio vs upstream):

| File | Lines | Code-only | What it is now |
|---|---:|---:|---|
| `app/__init__.py` | 123 | 0.37 | app factory, rewritten around lazy legacy loading |
| `app/config.py` | 104 | 0.50 | settings; lab limits added |
| `app/api/__init__.py` | 23 | 0.56 | blueprint declarations only |
| `app/utils/__init__.py` | 7 | 0.33 | docstring only |
| `app/utils/logger.py` | 193 | 0.68 | logger setup; request ids and JSON logs added |
| `app/utils/openai_chat_compat.py` | 101 | 1.00 | **unchanged upstream helper**, used by `providers/openai_compatible.py` |

Frontend: the default route `/` and all `/experiments/...` routes load new lab views, but the
bundle is built from the inherited shell: `App.vue` (normalised 0.59), `main.js` (0.80),
`router/index.js` (0.62), `i18n/index.js` (1.00), `api/index.js` (0.97, the axios instance used
by `api/lab.js`) and `locales/en.json` (line ratio 0.68; the `lab` section is new). The six legacy
views remain lazily loaded chunks served under `/legacy` even when the backend pipeline is off.

## 5. What is inherited and where it lives

Unchanged in kind from the baseline. The pipeline was not moved into a separate package; it stays
at its upstream paths and is isolated by wiring:

* `app/legacy.py` imports the route modules only when `SOCIMORROW_ENABLE_LEGACY=true` and the
  `legacy` extra's modules (`zep_cloud`, `camel`, `oasis`, `fitz`) are installed; otherwise
  `/api/graph`, `/api/simulation`, `/api/report` answer 503.
* Dependencies are in `[project.optional-dependencies] legacy` of `backend/pyproject.toml`.
* Docker builds the core by default (`WITH_LEGACY=0`).
* Frontend legacy views moved under `/legacy` with redirects from the old URLs.

| Subsystem | Files | Code-only vs upstream (current) | Baseline |
|---|---|---|---|
| Graph build, entity read, memory write-back (Zep) | `graph_builder.py`, `zep_entity_reader.py`, `zep_graph_memory_updater.py`, `zep_tools.py`, `utils/zep*.py` | 0.96-1.00 | same |
| Ontology, text processing | `ontology_generator.py`, `utils/ontology.py`, `text_processor.py`, `utils/file_parser.py` | 0.88-1.00 | same |
| Profiles and config generation | `oasis_profile_generator.py`, `simulation_config_generator.py` | 0.94, 0.96 | same |
| Simulation orchestration | `simulation_manager.py`, `simulation_runner.py`, `simulation_ipc.py`, `api/simulation.py` | 0.74-0.90 | 0.74-0.90 |
| OASIS execution | `scripts/run_parallel_simulation.py`, `scripts/action_logger.py` | 0.94, 0.79 | same |
| Report agent | `report_agent.py`, `api/report.py` | 0.93, 0.88 | same |
| Projects, tasks | `models/project.py`, `models/task.py` | 0.92, 0.78 | same |
| Frontend workflow | `Step1`-`Step5`, `GraphPanel`, `HistoryDatabase`, 5 view shells, API clients | 0.85-1.00 normalised | same |

Changes since the baseline in shared files are confined to the skeleton (`app/__init__.py`
0.90 to 0.37, `config.py` 0.76 to 0.50, `api/__init__.py` 0.80 to 0.56, `utils/__init__.py` 1.00 to
0.33, `utils/logger.py` 1.00 to 0.68) and `llm_client.py` (9 of 10 upstream definitions kept).
`scripts/test_profile_format.py` was removed. Shared non-test Python files: 35 (baseline 36),
median code-only ratio 0.94 (baseline 0.96), range 0.33-1.00.

## 6. Runtime dependencies

Counted with `uv export --frozen --no-dev --no-emit-project` (one line per resolved package;
platform markers are not applied, so a package with per-platform variants counts more than once).

| | Core (default) | Core + `legacy` extra | Upstream `7657031` |
|---|---:|---:|---:|
| Runtime packages | **28** | 137 | 149 |
| Direct dependencies | flask, flask-cors, waitress, openai, httpx, numpy, python-dotenv | + zep-cloud 3.25.0, camel-oasis 0.2.5, camel-ai 0.2.78, mcp, PyMuPDF, charset-normalizer, chardet, pydantic, torch (CPU) | flask, flask-cors, openai, zep-cloud 3.25.0, httpx, camel-oasis 0.2.5, camel-ai 0.2.78, PyMuPDF, charset-normalizer, chardet, python-dotenv, pydantic |
| torch | absent | 2.16.0+cpu on Linux/Windows (2.16.0 elsewhere; the two platform variants are counted as two lines above) | 2.9.1 with 15 `nvidia-*-cu12` packages and triton |
| Lock entries (`uv.lock`) | 138 (one lock for both) | | 185 |
| Installed size of the review environments | 93 MiB (`venv-core`) | 1.5 GiB (`venv-test`, legacy + dev) | not measured |

Frontend runtime dependencies: upstream's five (axios, d3, vue, vue-i18n, vue-router) plus two
self-hosted font packages.

## 7. Attribution and licence

| Item | State |
|---|---|
| `LICENSE` | AGPL-3.0 text, unchanged from upstream |
| `NOTICE` | credits the MiroFish Team with the upstream URL and licence, states modifications by zimiDev, credits OASIS by CAMEL-AI. Its sentence "The simulation engine is OASIS" predated v1; corrected in this review to say OASIS is used by the optional legacy pipeline |
| README | "Legacy integration and attribution" section and licence section credit MiroFish |
| `pyproject.toml` | authors: zimiDev, MiroFish Team; licence AGPL-3.0 |
| `docs/legacy.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `docs/architecture/overview.md` | name the fork origin |
| Git history | not rewritten; starts at the squashed import `8473b0e` |
| AGPL section 13 (source offer to network users) | the lab UI has no link to the source; see EXT-04 in [external-review.md](external-review.md) |

## 8. Reproducing

Scripts: `tools/sim.py`, `tools/codesim.py`, `tools/vuesim.py` from the baseline audit, plus a
best-match/verbatim-line script; outputs (`sim.tsv`, `codesim.tsv`, `vuesim.tsv`,
`newcheck.tsv`) were kept in the reviewer's scratch directory, not in the repository.

```bash
python3 sim.py <socimorrow> <mirofish> > sim.tsv
python3 codesim.py <socimorrow> <mirofish> sim.tsv > codesim.tsv
python3 vuesim.py <socimorrow> <mirofish> sim.tsv > vuesim.tsv
```
