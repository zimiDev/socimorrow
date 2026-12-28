<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/logo-dark.svg">
  <img src="./docs/logo-light.svg" alt="SociMorrow" width="420">
</picture>

**SociMorrow — An open-source AI Decision Lab for multi-agent decision experimentation.**

> [v1.0.0](https://github.com/zimiDev/socimorrow/releases/tag/v1.0.0) is published · [Try the browser demo](https://zimidev.github.io/socimorrow/).

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue.svg)](./LICENSE)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776ab)
![Node](https://img.shields.io/badge/node-20.19%2B%20%7C%2022.12%2B-339933)

[Quick start](#quick-start) · [Features](#key-features) · [Architecture](#architecture) · [Documentation](#documentation) · [Limitations](#limitations)

</div>

---

## What it is

SociMorrow lets you design a decision experiment (a research question, a synthetic population, a baseline and alternative scenarios), run it many times with agents on a simulated social network, and compare the outcomes. The default runtime works offline with no API key.

It is **not** a forecasting tool. Populations are synthetic and the models are not calibrated or validated against real people, so results are not predictions or evidence of real-world opinion. Runs with rule-based agents are seeded and reproducible for the same inputs, engine version and platform. Language-model inference is **not** deterministic.

## Key features

- **Native simulation engine**: event-driven, seeded, with four network types, bounded-confidence opinion influence, feeds and diffusion, interventions, budgets, pause/resume/cancel and checkpoints. See [engine models](docs/engine/models.md) and the [Python API](docs/engine/api.md).
- **Experiments**: hypotheses, population snapshots, baseline and alternative scenarios, replicated runs on shared seeds, experiment templates, clone and archive.
- **What-If analysis**: branch scenarios, run parameter sweeps and view one-at-a-time sensitivity.
- **Decision Tournament**: weighted-sum ranking with TOPSIS as a second opinion, thresholds, bootstrap rank stability, downside risk, dominance and rule-based counterarguments.
- **Analytics**: between-run variability, 95% confidence intervals and effect sizes against the baseline. Numbers are labelled `observed`, `heuristic` or `estimate` ([methodology](docs/lab/methodology.md)).
- **Evidence-linked reports**: claims cite run and metric ids. An optional language-model narrative is marked separately and is never treated as evidence. Export as zip, JSON or CSV.
- **Model providers**: offline (default), OpenAI-compatible, Anthropic, Gemini and Ollama, with per-run call, token and cost budgets.
- **Browser demo**: a reduced, rule-based version of the lab that needs no server.
- **Optional legacy document pipeline**: upload a document, build a knowledge graph and simulate with OASIS (needs LLM and Zep keys).

## Quick start

No API key is needed.

| Tool | Version |
|---|---|
| Node.js | 20.19+ or 22.12+ |
| Python | 3.11 or 3.12 |
| [uv](https://docs.astral.sh/uv/) | recent release |

```bash
git clone https://github.com/zimiDev/socimorrow.git
cd socimorrow
npm run setup   # frontend and core backend dependencies
npm run dev     # backend on 127.0.0.1:5001, UI on http://localhost:3000
```

Open <http://localhost:3000> and create an experiment from a template. Set `FRONTEND_PORT` or `FLASK_PORT` in `.env` if a port is busy.

To run the lab from a script instead, see the [worked examples](docs/examples/README.md).

### Docker Compose

```bash
cp .env.example .env   # set SOCIMORROW_USERNAME and SOCIMORROW_PASSWORD
docker compose up -d --build
```

The app is published on `127.0.0.1:3000` only, and the image targets linux/amd64. The pull-request CI has passed the amd64 Docker build and container smoke test; a fresh deployment of the final release is still pending (see [limitations](docs/limitations.md)). Production use, reverse proxy, backups and upgrades are covered in the [deployment guide](docs/deployment.md).

If you offer a modified version to users over a network, AGPL section 13 requires you to offer them its source. The UI shows a "Source code" link; set `SOCIMORROW_SOURCE_URL` to where your version's source is.

## Using a language model

Language models are opt-in. A key in `.env` alone selects nothing: set `SOCIMORROW_PROVIDER` to `openai`, `anthropic`, `gemini` or `ollama` (default `offline`) and configure that provider's key, URL or model. They are used for runs with `agent_policy: "llm"` and for optional report narratives. The `offline` provider returns placeholders, not model judgements, so runs with language-model agents are refused (409) while it is active.

Testing is mostly against mock transports. One small budgeted run sent 30 real requests through the OpenAI-compatible adapter to Gemini's OpenAI-compatible endpoint (17 ok, 12 x 429, 1 x 503; see [benchmarks](docs/benchmarks/results.md)). A two-request CPU Ollama integration smoke also passed with SmolLM2 (token accounting and budget guard verified; [CI logs](https://github.com/zimiDev/socimorrow/actions/runs/52237724926)). Anthropic and native Gemini have not been tested against real servers. See [providers](docs/providers.md) for configuration, budgets and prices.

## Architecture

One Flask process, one SQLite database and a small pool of run threads, for one trusted operator. Full description: [architecture overview](docs/architecture/overview.md).

```mermaid
flowchart LR
    UI["Web UI (Vue 3)"] --> Sec["Flask: host, origin, login, rate limits"]
    Sec --> API["/api/lab"] --> Svc["Lab services"]
    Svc --> DB[("SQLite")]
    Svc --> Analysis["Analytics, tournament, reports, exports"]
    Svc --> Runs["Run manager"]
    Runs --> Engine["Native engine"]
    Runs --> DB
    Runs --> Files[("Event logs, checkpoints")]
    Runs -->|"LLM agents only"| Prov["Providers"]
    Analysis -->|"report narrative only"| Prov
    Sec -.->|"optional, off by default"| Legacy["Legacy pipeline (OASIS, Zep, LLM)"]
    Demo["Static browser demo (no backend)"]
```

## Documentation

| Topic | Documents |
|---|---|
| Architecture | [Overview](docs/architecture/overview.md), [engine specification](docs/architecture/engine-spec.md) |
| Engine | [Models](docs/engine/models.md), [Python API](docs/engine/api.md) |
| Decision Lab | [HTTP API](docs/lab/api.md), [methodology](docs/lab/methodology.md), [examples](docs/examples/README.md) |
| Operation | [Deployment](docs/deployment.md), [providers](docs/providers.md), [troubleshooting](docs/troubleshooting.md), [CI status](docs/ci/status.md) |
| Trust | [Limitations](docs/limitations.md), [security policy](SECURITY.md), [security audit](docs/security/audit-v1.md) |
| Legacy | [Legacy pipeline](docs/legacy.md), [legacy analytics](docs/features/analytics.md) |

## Testing

```bash
npm test                              # backend and frontend unit tests
npm run build                         # frontend build
(cd frontend && npm run test:e2e)     # Playwright, mocked API
(cd frontend && npm run test:e2e:real)  # Playwright, real backend
```

Playwright browsers must be installed first. Without the `legacy` extra, legacy backend tests are skipped. See the [v1.0 pull request checks](https://github.com/zimiDev/socimorrow/pull/12/checks) for current CI status; a passing earlier run is not proof for a newer commit.

## Security model

SociMorrow is a **single-operator** application, not a multi-tenant service: one shared login gives access to all data and to the configured provider budget, and workspaces are not a security boundary. Keep it on loopback, or set operator credentials and put it behind an HTTPS reverse proxy. See [SECURITY.md](SECURITY.md) and the [audit and hardening guide](docs/security/audit-v1.md). The audit was an internal code review, not a penetration test, and did not cover the frontend.

## Limitations

Read the [full list](docs/limitations.md). The most important:

1. Models are not calibrated or validated against real people; results are not forecasts.
2. Populations are synthetic, and interventions encode your own assumptions.
3. Confidence intervals cover seed-to-seed variation only, not uncertainty about the population, parameters or model.
4. Language-model runs are not reproducible. The OpenAI-compatible adapter has met a hosted server in one small run, and Ollama has passed a local two-request smoke; Anthropic and native Gemini remain untested against live servers.
5. Single operator, one process per SQLite database, no multi-tenant access.

## Interactive demo

[![SociMorrow v1 Decision Lab — browser demo strategy comparison](https://github.com/zimiDev/zimiDev/raw/35c582b42cb3edbc32621132e8bbee72a39e92ae/assets/profile-v4/socimorrow-v1-results.jpg)](https://zimidev.github.io/socimorrow/)

*Current v1 Decision Lab browser demo (rule-based agents, synthetic population).* The legacy screenshots further below depict the optional inherited pipeline only.

The demo in [`frontend/public/demo`](frontend/public/demo/README.md) runs design, population, strategies, replicated runs, results and the Decision Tournament entirely in the browser. It uses rule-based agents and smaller limits than the full engine.

```bash
python -m http.server 8080 --directory frontend/public
# open http://localhost:8080/demo/
```

The [published v1 browser demo](https://zimidev.github.io/socimorrow/) was smoke-tested on 2026-12-27: the default pricing experiment completed 15 runs (200 synthetic agents, 3 strategies × 5 replicates, 48 ticks, seed 42) and displayed results and a Decision Tournament. This is the reduced rule-based browser engine, not the full server or a real-world forecast.

## Legacy integration and attribution

SociMorrow began as an AGPL-3.0 fork of [MiroFish](https://github.com/666ghj/MiroFish) by the MiroFish Team. Version 1 adds an independent native engine and Decision Lab. The inherited document-to-simulation pipeline is now optional and disabled by default; it uses [OASIS](https://github.com/camel-ai/oasis) by CAMEL-AI and [Zep Cloud](https://app.getzep.com/) as optional dependencies, and sends uploaded material to the configured LLM and Zep services. To enable it, follow the [legacy guide](docs/legacy.md). Its UI is served under `/legacy`. See [NOTICE](NOTICE).

The screenshots below show this **legacy** workflow, not the Decision Lab.

<table>
<tr>
<td width="50%"><img src="./docs/screenshots/home.png" alt="Legacy home: upload a document and ask a question"/><br/><sub><b>Upload a document and ask a question</b></sub></td>
<td width="50%"><img src="./docs/screenshots/graph.png" alt="Legacy knowledge graph of people and organizations"/><br/><sub><b>Knowledge graph</b></sub></td>
</tr>
<tr>
<td width="50%"><img src="./docs/screenshots/report.png" alt="Legacy report"/><br/><sub><b>Report</b></sub></td>
<td width="50%"><img src="./docs/screenshots/chat.png" alt="Legacy chat with agents and the report agent"/><br/><sub><b>Chat with agents</b></sub></td>
</tr>
</table>

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md), the [Roadmap](ROADMAP.md) and the [Changelog](CHANGELOG.md).

Maintained by [zimiDev (Azimjon Yusupov)](https://github.com/zimiDev) · [Portfolio](https://zimi.uz/).

## License

SociMorrow modifications © 2026 [zimiDev](https://github.com/zimiDev). Original work © the MiroFish Team. Licensed under the [GNU AGPL-3.0](./LICENSE); see [NOTICE](./NOTICE) for attribution.
