# SociMorrow native engine — technical specification

Status: authoritative spec for the v1.0 "AI Decision Lab" work (branch `feature/independent-decision-lab`).
This document is written from scratch for SociMorrow. It does not describe or port MiroFish or CAMEL-OASIS
internals; the native engine must be implemented from this spec only.

## 1. Goals

- Default production engine for every new experiment. Runs fully offline (no API keys, no OASIS, no Zep).
- Event-driven, seeded, reproducible when agents are rule-based. LLM-backed agents are supported but
  their outputs are **not** deterministic; the run manifest records this.
- Observable: every state change is a structured event; the run can be paused, resumed, cancelled and
  checkpointed; crashes resume from the last checkpoint.
- Bounded: a ResourceGovernor caps agents, events, wall time, LLM calls, tokens and cost per run.

## 2. Package layout (Python, `backend/app/`)

```
engine/                 # pure simulation core, no Flask, no I/O except via interfaces
  rng.py                # PCG32 seeded RNG (identical algorithm in frontend/public/demo/engine.mjs)
  clock.py              # SimulationClock: integer ticks, tick -> simulated time mapping
  events.py             # Event dataclasses + EventScheduler (priority queue ordered by (tick, priority, seq))
  world.py              # WorldState: agents, opinions, posts, exposures, network, counters
  network.py            # interaction networks: random (Erdős–Rényi), small_world (Watts–Strogatz), scale_free (Barabási–Albert), groups (stochastic block)
  population.py         # PopulationEngine: build agents from a PopulationSpec (distributions, groups, seed)
  behavior.py           # BehaviorEngine: decide actions per agent per tick (rule-based policy); LLM policy adapter interface
  interaction.py        # InteractionEngine: feed/exposure selection, influence update, diffusion
  memory.py             # MemoryEngine interface + InMemory/SQLite backends (+ optional vector retrieval)
  agent_runtime.py      # AgentRuntime: async execution of agent decisions with concurrency limit
  governor.py           # ResourceGovernor: budgets and limits, raises BudgetExceeded
  metrics.py            # MetricsCollector: per-tick metrics (see §6)
  checkpoint.py         # CheckpointManager: serialize/restore full engine state (JSON, versioned)
  simulation.py         # SimulationEngine: main loop, lifecycle (pending/running/paused/cancelled/completed/failed)
  experiment.py         # ExperimentRunner: scenarios × replications, shared population, interventions, sweeps
lab/                    # domain layer (Experiment-first product)
  models.py             # dataclasses / schemas for domain entities (§4), JSON-schema validation
  store.py              # SQLite persistence (stdlib sqlite3), repositories
  migrations/           # numbered SQL migrations + runner (schema_version table)
  services.py           # application services used by the API
  tournament.py         # Decision Tournament (MCDA)
  analytics.py          # experiment-level analytics (effect sizes, variability, sensitivity)
  report.py             # Decision report assembly (evidence-linked)
  templates.py          # experiment templates
providers/              # provider-agnostic intelligence layer (§7)
api/v1_lab.py           # REST API for the lab (§8), mounted at /api/lab
```

Engine modules must not import Flask, `camel`, `oasis`, `zep_cloud` or anything under `app/services/` (legacy).

## 3. Core model

### Agent
`id: str` (`a0001`…), `name`, `group`, `demographics: dict` (age_band, region, occupation, … free keys),
`traits`: `openness, conformity, activity, influence, stubbornness` each in [0,1],
`opinion: float` in [-1, 1] (support of the decision under study: −1 strongly against, +1 strongly for),
`confidence: float` [0,1], `policy: "rule" | "llm"`, `memory_key`.

### WorldState
Agents, directed follow network, posts (`id, tick, author, stance, text, parent, reach`), per-agent exposure
sets, counters. Serializable to plain JSON.

### Events
`Event(tick, kind, payload, priority=0, seq)`. Kinds: `tick_start, agent_act, post_created, post_seen,
opinion_changed, intervention_applied, tick_end, checkpoint, run_paused, run_resumed, run_cancelled,
run_completed, run_failed, budget_exceeded`. All events are appended to the run's event log
(JSON lines, persisted through the store) and streamed to observers.

### Tick loop (one tick = one simulated hour by default)
1. Apply scheduled interventions for this tick.
2. Activation: each agent acts with probability `activity × diurnal(tick)` (RNG-driven, agent order shuffled by RNG).
3. For each active agent (AgentRuntime, concurrency-limited): build feed (InteractionEngine), observe feed
   (record exposures), update opinion (influence model), choose action (BehaviorEngine): `post | reply |
   endorse | ignore`, emit events.
4. Diffusion: endorsed posts increase reach to followers of the endorser.
5. MetricsCollector records tick metrics; CheckpointManager checkpoints every N ticks.

### Influence model (rule-based, documented in docs/engine/models.md)
Bounded-confidence social influence: for each seen post with stance `s` from author `j`:
if `|opinion_i − s| < epsilon_i` (epsilon from openness), then
`opinion_i += mu × (1 − stubbornness_i) × w_ij × (s − opinion_i)` with `w_ij` from author influence and
tie strength; repulsion when `|opinion_i − s| > rejection_threshold` (optional, configurable).
Interventions can shift opinions, change activity, inject posts, add/remove edges, or alter exposure
(e.g. "campaign reaches 30% of group X with stance +0.6 at tick 12").
All parameters are configuration, recorded in the manifest.

### Rule-based content
Posts carry numeric stance; text is produced from templates (`behavior.py`) for readability, clearly
marked `generated_by: "template"`. LLM policy produces text + stance through validated JSON (§7).

## 4. Domain entities (lab/models.py)
Workspace, Experiment (research_question, decision_objective, status draft/ready/running/completed/archived,
version), Hypothesis, Population (spec + snapshot), Agent (snapshot rows), Scenario (baseline flag,
parameters, interventions), Intervention, SimulationRun (scenario, replicate index, seed, status, engine
version, manifest), Observation (recorded facts: events/metrics references), Metric (name, value, run,
tick, kind: observed|heuristic|estimate), DecisionReport (sections, each claim linked to evidence ids,
llm_interpretation flagged separately). Every entity has `id` (prefix + 12 hex), timestamps, schema_version.

## 5. Experiment workflow
Research question → objective → hypotheses → population → baseline scenario → alternatives →
interventions → replicated runs (same population snapshot, seeds `base_seed + replicate`) →
comparative analytics → decision tournament → report → export.
Clone/archive/resume/compare experiments. Parameter sweeps generate scenario grids.

## 6. Metrics (per tick and per run)
mean/median opinion, opinion histogram (10 bins), share support (>0.2)/oppose (<−0.2)/neutral,
polarization (variance and bimodality coefficient), consensus (share within ±0.1 of median),
posts/replies/endorsements counts, reach, diffusion depth, active agents, opinion change magnitude,
behaviour clusters (k-means on per-agent behaviour vectors, seeded), LLM calls/tokens/cost/latency.
Run-level: final values + time-to-consensus. Experiment-level: per-scenario distributions across
replicates, mean ± 95% CI (t), between-run SD, effect size vs baseline (Cohen's d / Hedges' g,
difference in means with CI), sensitivity (one-at-a-time sweep slopes). Each metric is tagged
`observed`, `heuristic` or `estimate`.

## 7. Providers (`providers/`)
Interface `ChatProvider.complete(messages, schema=None, max_tokens, temperature, timeout) -> Completion`
(text, parsed JSON, usage tokens, latency, model, provider). Implementations: `openai_compatible`
(OpenAI SDK, also used for Ollama/Gemini OpenAI endpoints), `anthropic` (HTTP via httpx), `gemini`
(OpenAI-compatible endpoint), `ollama` (OpenAI-compatible endpoint, capability probe), `offline`
(rule-based, no network). Shared: timeout, retry with exponential backoff + Retry-After, concurrency
semaphore, budget checks via ResourceGovernor, token/cost accounting (prices configurable, never
invented), capability detection (json mode, tool use, context size where known), structured output
validation with repair-once. Credentials only from environment/server config; never returned by the API.

## 8. API (`/api/lab`)
REST JSON, ids validated with `app/utils/ids.py`-style patterns. Resources: workspaces, experiments
(+ clone/archive/resume), populations (+ templates, preview), scenarios, interventions, runs
(start, pause, resume, cancel, events stream via polling cursor), compare, tournaments, reports,
exports (json/csv/zip with manifest), providers (list, capabilities, test), templates.

## 9. Reproducibility
Run manifest: engine version, schema versions, seed, full config snapshot, population snapshot hash,
input hashes, provider/model ids (no secrets), git commit, Python version, timestamps. Rule-based runs with
the same manifest reproduce identical event logs (tested). LLM runs are not deterministic.

## 10. Legacy
The MiroFish-derived graph/OASIS/Zep pipeline stays only as an optional, isolated integration
(`legacy` extra, disabled by default) until removed; the default runtime never imports it.
