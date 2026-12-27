# Roadmap

SociMorrow is an open-source AI Decision Lab for multi-agent decision experimentation. This is a
direction, not a promise: there are no dates, and priorities can change.
[CHANGELOG.md](CHANGELOG.md) records what was released.

## Built, not yet released

On the development branch:

* Native multi-agent simulation engine, independent of the legacy stack
* Decision Lab API: experiments, scenarios, replicated runs, comparison, tournament, reports,
  export
* Provider layer (offline, OpenAI-compatible, Anthropic, Gemini, Ollama)
* The MiroFish-derived pipeline as an optional integration
* Browser demo, and an internal security audit
* Web interface for the Decision Lab
* Reproducible benchmarks, continuous integration and deployment documentation
* Project and contributor documentation

## Next: verify what exists

* Verify the Docker Compose setup and publish a container image (CI already builds and
  smoke-tests the image)
* Test each provider adapter against a real server
* Verify the optional legacy pipeline end to end

## Later: candidates

* Calibration and validation against known historical datasets, with uncertainty reporting and
  sensitivity analysis. No claim about predictive quality will be made without this.
* Multi-tenant access with per-project authorization and quotas
* Distributed workers with durable leases and cancellation
* A PostgreSQL store (an interface exists; no implementation)
* A local replacement for Zep in the legacy pipeline, or removal of that pipeline

## History and attribution

SociMorrow began as an AGPL-3.0 fork of [MiroFish](https://github.com/666ghj/MiroFish), whose
simulations run on [OASIS](https://github.com/camel-ai/oasis) by CAMEL-AI. Version 1 adds an
independent native engine and lab; the earlier pipeline remains as an optional integration. See
[NOTICE](NOTICE).

To propose something, open an issue (see [CONTRIBUTING.md](CONTRIBUTING.md)).
