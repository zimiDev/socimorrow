# Known limitations

Read this before drawing a conclusion from SociMorrow. It consolidates the limitations recorded in
[methodology](lab/methodology.md), [engine models](engine/models.md), [providers](providers.md),
[legacy](legacy.md), the [security audit](security/audit-v1.md) and the
[demo notes](../frontend/public/demo/README.md). Project status is as of 2026-12-28 and will age.

## Scientific validity

* **The models are not calibrated or validated against real people.** Bounded-confidence influence
  and the rule policy are deliberately simple. Results describe what the model does under its
  assumptions; they are not forecasts or evidence of public opinion.
* **Populations are synthetic.** Groups, traits, opinions and networks are assumptions from the
  user or a template. Demographics are labels that no model equation reads. `confidence` never
  changes during a run.
* **Interventions encode assumptions.** A `shift_opinion` sets the effect you then measure.
* **Message wording has no effect** under the rule policy; template posts carry only a stance.
* **Intervals cover seed-to-seed variation only**, not uncertainty about the population, the
  parameters or the model. No correction is made for multiple comparisons.
* "Supported" means the 95% CI of a paired difference clears `min_effect` (default 0), so a
  negligible effect can be "supported".
* Tournament scores are relative to the scenarios compared and depend on your weights. The
  bootstrap understates uncertainty with few replicates. TOPSIS here uses min-max, not vector,
  normalisation.
* Sensitivity analysis is one-at-a-time: no interactions or non-linearity.
* Several metrics are heuristics (support/oppose thresholds, consensus, bimodality, behaviour
  clusters). Cluster matching across replicates by size rank is approximate. Memory search is
  lexical, not semantic.

## Reproducibility

* Rule-based runs are identical for the same inputs, engine version and platform. Bit-identical
  results across CPUs, C libraries, Python or numpy versions are not guaranteed.
* **Language-model agents are not deterministic**, including local Ollama.
* The JavaScript demo matches the Python engine in its parity fixtures (floats within 1e-9), not
  necessarily for every seed or platform, and has no LLM agents, persistence or checkpoints.

## Providers

* Testing is mostly against mock transports. One small budgeted run sent 30 real requests through
  the OpenAI-compatible adapter to Gemini's OpenAI-compatible endpoint (17 ok, 12 x 429, 1 x 503;
  see [benchmarks](benchmarks/results.md)). Ollama passed a two-call local model integration and budget smoke ([CI logs](https://github.com/zimiDev/socimorrow/actions/runs/52237724926)). **Anthropic and native Gemini remain untested against real servers.** This does not validate end-to-end LLM simulation quality or paid API reliability.
* Text messages only: no tool use, vision or streaming. Some capability values are static and
  unverified.
* Token and cost budgets can be overshot by calls in flight; token limits cannot be enforced if a
  server reports no usage; prices are never built in. A report narrative is outside run budgets.
* Structured output validation supports a subset of JSON Schema keywords.

## Security

* **Single operator, not multi-tenant.** One shared HTTP Basic login gives access to everything
  and can spend the provider budget. Workspaces are not a security boundary.
* No TLS, logout or password rules in the app; use an HTTPS proxy.
* Rate limits are in memory and per peer address (shared behind a proxy). No storage quotas; zip
  exports are built in memory. Database, checkpoints and event logs are unencrypted.
* DNS rebinding of provider host names is possible and `https` to private networks is allowed.
* Prompt injection can sway what a simulated agent says, though agents have no tools.
* The audit was an internal code review, not a penetration test, and did not cover the frontend.

## Scale and operation

* One process per database; SQLite only (PostgreSQL is not implemented). No distributed workers.
* Default server limits include 5000 agents, 500 ticks, 30 replicates and 50 scenarios. Python
  threads do not make CPU-bound rule runs run in parallel.

## Verification status

* PR #12 has remote CI evidence, including a passing amd64 container build and smoke test. Check the latest [PR checks](https://github.com/zimiDev/socimorrow/pull/12/checks) for current status.
* Only linux/amd64 is targeted; a fresh deployment of the final release has not been verified.
* The v1.0 public browser demo was published ([deployment run](https://github.com/zimiDev/socimorrow/actions/runs/52078322322)) and its default pricing experiment completed in a browser smoke test on 2026-12-27. The full server deployment remains unverified.

## Legacy pipeline

* Needs an LLM key and Zep Cloud; uploaded material is sent to both. No offline mode.
* A live LLM + Zep + OASIS run was not verified in the audits.
* `camel-oasis` pins old packages with known advisories (listed in
  `.github/pip-audit-ignore.txt`). Large install; high token use; no pause or resume.
* Its lexicon sentiment analysis is not validated (see [analytics](features/analytics.md)).
