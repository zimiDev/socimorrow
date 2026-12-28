# Benchmark results

Every number here was measured on one machine by the suites in `backend/benchmarks/`. They describe this laptop, not a server, and are not guarantees.

## Machine

| | |
|---|---|
| CPU | 11th Gen Intel(R) Core(TM) i7-1165G7 @ 2.80GHz (8 logical cores) |
| RAM | 14.8 GiB |
| OS | Ubuntu 26.04.1 LTS, kernel 7.0.0-48-generic |
| Python | 3.12.16 |

## How to read these numbers

- **The machine was not idle.** It is a laptop in desktop use, and other development work ran alongside some suites. Each section states the load average. Thermal throttling and frequency scaling were not controlled.
- **The code moved during the measurements.** The suites ran on 26 and 27 December 2026, at the commits shown per section, several with uncommitted changes in `backend/app` (listed in each JSON file as `uncommitted_backend_app_files`).
- **Rule-based and language-model results are separate.** Everything except the "Real language model" section uses the rule policy and makes no network calls.
- Times are wall clock. Ranges in brackets are min-max.

## Engine (rule policy, 48 ticks)

Default population, seed 1, events not kept in memory, no database. Three repetitions, each in a new process. All repetitions of a size produced the same event-log hash.

| Agents | Wall time, s | Events | Events/s | Agent steps/s | Peak RSS, MiB | KiB/agent built | KiB/agent peak | Population build, s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 0.081 (0.078-0.111) | 3,117 | 38,500 | 19,540 | 39.8 | 4.28 | 28.6 | 0.003 |
| 500 | 0.333 (0.321-0.343) | 15,390 | 46,268 | 22,620 | 42.0 | 4.1 | 10.54 | 0.015 |
| 1000 | 0.772 (0.728-0.821) | 32,405 | 41,992 | 20,226 | 44.6 | 3.94 | 7.95 | 0.037 |
| 5000 | 5.188 (4.766-5.247) | 163,292 | 31,474 | 15,280 | 67.0 | 3.45 | 6.18 | 0.211 |
| 10000 | 9.953 (9.339-10.132) | 327,909 | 32,945 | 15,963 | 94.4 | 3.21 | 5.9 | 0.421 |

- Importing `app.engine` took 0.15-0.17 s (median per size).
- An agent step is one activated agent in one tick. "KiB/agent built" is the resident memory added by building the population and engine, divided by agents. "KiB/agent peak" is peak RSS minus RSS after import, divided by agents; at 100 agents it is dominated by fixed overhead.
- Earlier runs of this suite on 2026-12-27 gave medians of 0.076-0.085, 0.299-0.348, 0.616-0.773, 3.49-4.01 and 8.73-8.80 s at load 1.2-3.1 (their raw files were overwritten). A run during a video render (load about 9) was about 2x slower. Treat a spread of about 25% as normal on this machine.

Raw data: [`engine.json`](../../backend/benchmarks/results/engine.json). Measured 2026-12-27 07:34 UTC at `bf76ce3` (with the uncommitted files listed in the JSON), 1-minute load average 1.76 at start, 4.34 at end.

## Replicated experiment throughput

3 scenarios x 5 replicates = 15 runs, 500 agents, 48 ticks, three repetitions. `ExperimentRunner` keeps results in memory; the lab `RunManager` also writes per-tick rows, event files and a checkpoint every 5 ticks.

| Executor | Concurrency | Total, s | Speedup vs 1 |
|---|---:|---:|---:|
| ExperimentRunner | 1 | 5.02 (4.97-5.37) | 1.0 |
| ExperimentRunner | 2 | 7.27 (6.84-7.43) | 0.69 |
| ExperimentRunner | 4 | 9.45 (8.60-9.46) | 0.531 |
| lab RunManager | 1 | 9.63 (9.13-10.08) | 1.0 |
| lab RunManager | 2 | 13.56 (10.07-13.94) | 0.71 |
| lab RunManager | 4 | 13.68 (12.66-15.01) | 0.704 |

**Concurrency does not speed up rule-based runs; it usually slows them down.** Both executors use threads, the work is CPU-bound, and CPython's global interpreter lock lets one thread run Python at a time. Setting concurrency above 1 is only useful when runs spend their time waiting on a language model. Processes instead of threads: NOT MEASURED (not implemented).

Raw data: [`experiment.json`](../../backend/benchmarks/results/experiment.json). Measured 2026-12-27 06:30 UTC at `09dc2d7`, 1-minute load average 1.39 at start, 3.36 at end.

### Checkpoint fix

Profiling one persisted 500-agent run showed about 70% of the time (2.19 of 3.14 s under cProfile) in `json.dump` while writing checkpoints. `json.dump` to a file uses the pure-Python encoder. `CheckpointManager.save` now writes `json.dumps(...)`, which uses the C encoder and produces the same bytes.

Lab `RunManager`, median total seconds:

| Concurrency | Before, 26 Dec | Before, rerun 27 Dec | After, 27 Dec |
|---:|---:|---:|---:|
| 1 | 15.37 | 14.72 | 9.63 |
| 2 | 20.51 | 17.27 | 13.56 |
| 4 | 17.00 | 20.77 | 13.68 |

The rerun was taken minutes after the "after" run, on a copy of the tree with the original `checkpoint.py`; that copy also contained other uncommitted changes and ran under higher load. `ExperimentRunner`, which writes no checkpoints, varied between these three sessions by about 20% at concurrency 1 and up to about 55% at concurrency 4, so read the improvement as roughly a third at concurrency 1, not as an exact factor.

Raw data: [`experiment_before_checkpoint_fix.json`](../../backend/benchmarks/results/experiment_before_checkpoint_fix.json), [`experiment_before_checkpoint_fix_rerun.json`](../../backend/benchmarks/results/experiment_before_checkpoint_fix_rerun.json).

## API latency

The real app from `create_app()` with temporary storage, served by waitress (8 threads) on loopback; one sequential client over a keep-alive connection; rate limiting switched off. This measures single-request latency, not throughput under concurrent load (NOT MEASURED). The experiment used has 3 scenarios x 5 completed replicates, 500 agents, 48 ticks.

| Request | n | p50, ms | p95, ms | p99, ms | Response bytes | Condition |
|---|---:|---:|---:|---:|---:|---|
| /health (GET) | 200 | 0.834 | 2.665 | 3.914 | 47 | - |
| /api/lab/meta (GET) | 200 | 0.986 | 1.428 | 1.951 | 1,188 | - |
| list experiments (GET) | 200 | 3.08 | 4.568 | 4.999 | 26,574 | 50 experiments |
| population preview (POST) | 100 | 64.221 | 98.779 | 127.064 | 5,775 | 1000 agents |
| compare (GET) | 50 | 468.057 | 547.583 | 576.874 | 118,227 | 3 scenarios x 5 replicates, 500 agents, 48 ticks |
| export zip (GET) | 20 | 73.611 | 115.592 | 118.747 | 137,742 | 3 scenarios x 5 replicates, 500 agents, 48 ticks; no tournaments or reports stored yet |
| report generation (POST) | 30 | 460.062 | 543.137 | 592.08 | 32,200 | 3 scenarios x 5 replicates, 500 agents, 48 ticks; 1 stored tournament; no LLM narrative |
| tournament (POST) | 30 | 35.692 | 60.632 | 63.417 | 4,854 | 3 scenarios x 5 replicates, 500 agents, 48 ticks; 3 strategies, 1000 bootstrap iterations |
| create experiment (POST) | 200 | 1.537 | 2.983 | 3.135 | 627 | no template; database grows from 50 to 250 experiments |

With fewer than 100 samples, p99 is the slowest sample. `compare` and report generation read every run's full series from the database on each request, which is why they are the slowest.

Raw data: [`api.json`](../../backend/benchmarks/results/api.json). Measured 2026-12-27 06:40 UTC at `1a69012`, 1-minute load average 2.88 at start, 3.19 at end.

## Database and storage

SQLite 3.54.1, WAL mode. 15 runs of 48 ticks per population size. The engine records 20 values per tick, not 50.

| Agents | Database growth per run, KiB | Event file per run, MiB | Events in one run |
|---:|---:|---:|---:|
| 100 | 37.3 | 0.35 | 3,458 |
| 500 | 37.3 | 1.90 | 18,686 |
| 1000 | 37.3 | 3.75 | 35,693 |

Database growth excludes event files and the population snapshot, which is stored once per experiment. Events are JSONL files next to the database, not rows.

| Query (p50 / p95 ms) | 100 agents | 500 agents | 1000 agents |
|---|---:|---:|---:|
| run_metrics service call (48 tick rows, final metrics, summary) | 0.628 / 1.316 | 0.596 / 1.175 | 0.629 / 1.282 |
| run_ticks SELECT with JSON decoding (48 rows) | 0.421 / 0.515 | 0.418 / 0.449 | 0.448 / 0.832 |
| events page, 500 events from the start (JSONL file, not SQLite) | 1.928 / 2.107 | 1.805 / 1.999 | 2.115 / 3.68 |
| events page, 500 events from the middle (JSONL file) | 1.955 / 2.195 | 1.864 / 2.021 | 1.977 / 3.361 |
| list runs page (15 runs) | 1.133 / 1.207 | 1.122 / 1.485 | 1.494 / 2.541 |

Synthetic check of the requested shape (48 ticks x 50 metrics, table holding 100 runs, query plus JSON decoding): p50 1.085 ms, p95 1.932 ms, p99 2.139 ms over 500 queries.

Raw data: [`database.json`](../../backend/benchmarks/results/database.json). Measured 2026-12-27 06:39 UTC at `1a69012`, 1-minute load average 3.29 at start, 2.89 at end.

## Startup

10 repetitions, each a new interpreter with a warm file cache. A truly cold disk cache: NOT MEASURED.

| Measurement | Median (min-max), s |
|---|---:|
| `import app` + `create_app()`, inside the process | 0.616 (0.573-0.698) |
| The same, whole process including interpreter start and exit | 0.803 (0.751-0.909) |
| `serve.py` launch to first `/health` 200 | 0.708 (0.667-0.833) |

Raw data: [`startup.json`](../../backend/benchmarks/results/startup.json). Measured 2026-12-27 06:39 UTC at `1a69012`, 1-minute load average 2.82 at start, 2.78 at end.

## Real language model (one small sample)

**LLM outputs are nondeterministic.** A rerun will produce different text, actions, token counts and latencies. This is a check that the path works, with its failure behaviour, not a benchmark of the model.

Provider: OpenAI-compatible endpoint at `generativelanguage.googleapis.com`, model `gemini-2.5-flash`. 12 agents, 4 ticks, 1 scenario, 2 replicates, run and provider concurrency 2. Hard cap: 80 requests and 60,000 tokens.

| Measurement | Value |
|---|---:|
| HTTP requests sent, including retries | 30 |
| Successful (200) | 17 |
| Rate limited (429, `RESOURCE_EXHAUSTED`) | 12 |
| Unavailable (503) | 1 |
| Model-backed decisions, including fallbacks | 21 |
| Decisions that fell back to the rule policy (rate limit) | 4 |
| Prompt / completion tokens | 4,685 / 1,003 |
| Latency of successful requests, p50 / p95 | 1.07 s / 3.47 s |
| Wall time, 2 LLM runs | 11.07 s |
| Wall time, same 2 runs with the rule policy | 0.026 s |
| Cost | not computed: no price is configured for this model |

| Run | Policy | Posts | Replies | Endorsements | Final mean opinion | Fallbacks |
|---|---|---:|---:|---:|---:|---:|
| replicate 0 | LLM | 4 | 4 | 3 | 0.0272 | 4 |
| replicate 1 | LLM | 4 | 3 | 0 | 0.0114 | 0 |
| replicate 0 | rule | 0 | 0 | 0 | 0.0175 | 0 |
| replicate 1 | rule | 0 | 0 | 0 | 0.0175 | 0 |

- Both runs completed. The rate limit, not compute, limits this key: 12 of 30 requests were refused. Larger LLM experiments on the same quota should be expected to fall back to rules often; check `fallbacks` in the run usage before interpreting results.
- The rule-based runs produced no posts at this tiny size, so the table shows that the two policies behave differently, not which is better.
- Token counts are those the API reported for successful requests.

Raw data: [`llm.json`](../../backend/benchmarks/results/llm.json). Measured 2026-12-27 06:41 UTC at `1a69012`, 1-minute load average 2.77 at start, 2.57 at end.

## Frontend build

`npm run build` (Vite) took 4.5 s and wrote 72 files, 954 KiB in total. Gzip sizes are computed at level 9. Page load time in a browser: NOT MEASURED.

| File (all of 10 KiB or more) | KiB | gzip KiB |
|---|---:|---:|
| `assets/index-_lzeKehw.js` | 303.6 | 109.1 |
| `assets/ReportView-CcDYG08Y.css` | 51.8 | 7.2 |
| `assets/ReportView-C0-MpEIL.js` | 49.4 | 13.0 |
| `assets/graph-DOTJoQVa.js` | 43.6 | 14.7 |
| `assets/transform-DxHvPgzs.js` | 36.1 | 12.1 |
| `assets/Step2EnvSetup-CGMoVVYz.js` | 29.8 | 8.2 |
| `assets/InteractionView-FcLYIqc3.css` | 28.5 | 4.7 |
| `demo/app.mjs` | 26.0 | 8.5 |
| `assets/InteractionView-CDGkcr5T.js` | 24.7 | 7.6 |
| `assets/SimulationRunView-tbFX6stQ.js` | 24.4 | 7.2 |
| `assets/Home-W0ju8jyV.css` | 24.3 | 4.5 |
| `assets/Step2EnvSetup-CAh7XpOD.css` | 23.1 | 4.0 |
| `assets/Home-D2w03Edh.js` | 20.3 | 7.1 |
| `assets/MainView-CqIRUFy8.js` | 14.9 | 5.0 |
| `assets/ScenariosView-CPvvhL9X.js` | 13.8 | 4.4 |
| `assets/DynamicsView-DNDQ1Y_L.js` | 13.5 | 5.0 |
| `assets/index-XozfhgCO.css` | 12.8 | 3.5 |
| `assets/SimulationRunView-DMpowhx1.css` | 12.2 | 2.6 |
| `assets/PopulationView-CQILwd2X.js` | 12.1 | 3.8 |
| `assets/useWidth-BKbYSUjg.js` | 10.3 | 4.3 |

The JSON file lists every file.

Raw data: [`frontend_build.json`](../../backend/benchmarks/results/frontend_build.json). Measured 2026-12-27 06:39 UTC at `1a69012`, 1-minute load average 2.89 at start, 2.82 at end.

## Not measured

| Item | Reason |
|---|---|
| Concurrent API load | only sequential latency was in scope |
| Process-based parallelism | not implemented |
| Docker image or container performance | not in scope |
| Other hardware, other Python versions | one machine only |
| LLM cost | no price configured |
| LLM behaviour beyond 12 agents | quota and rate limits |

## Reproduce

From `backend/`, on Linux (the suites read `/proc`):

```bash
export BENCH_SCRATCH=$(mktemp -d)            # all databases go here, never backend/data
uv run python benchmarks/engine_bench.py
uv run python benchmarks/experiment_bench.py
uv run python benchmarks/db_bench.py
uv run python benchmarks/api_bench.py        # uses port 4180 (--port)
uv run python benchmarks/frontend_build.py   # needs npm install in frontend/
uv run python benchmarks/startup_bench.py    # port 4181; needs the frontend build
uv run python benchmarks/llm_bench.py --yes  # spends quota; reads LLM_* from .env
```

Each suite overwrites its JSON file in `backend/benchmarks/results/`. `results/20261226T125929Z.json` is from an earlier version of `engine_bench.py` and is not used here.


## Local Ollama adapter integration (CI, 2026-12-28)

This is a separate, two-request transport and budget smoke on a GitHub Actions CPU runner, not the laptop throughput benchmarks above. [Run logs](https://github.com/zimiDev/socimorrow/actions/runs/52237724926). Ollama 0.40.26, image digest `sha256:668c3d617fb5909328accbb74eb435e2fde5573a6b8227636c6d90fa0abf52b5`, model `smollm2:135m-instruct-q4_0`, digest `dbc9f6c89cb0673427e7215f12b0e71f1bcc716b780ec71da36c8dc6d28ab591`.

| Request | Prompt tokens | Completion tokens | Adapter latency |
|---|---:|---:|---:|
| 1 | 35 | 16 | 0.791 s |
| 2 | 35 | 7 | 0.033 s |

Both returned nonempty generated responses. A third call was refused by `max_calls=2`; ledger had two successful calls. These two illustrative latencies include varying cold/warm overhead and are not statistically representative. No hosted paid API, private prompt, or model weight was published.
