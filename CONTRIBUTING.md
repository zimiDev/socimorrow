# Contributing

SociMorrow is an open-source AI Decision Lab for multi-agent decision experimentation, maintained
by zimiDev. It began as a fork of [MiroFish](https://github.com/666ghj/MiroFish); the native
engine and Decision Lab are independent of it, and the earlier pipeline (using
[OASIS](https://github.com/camel-ai/oasis) by CAMEL-AI) remains optional. Preserve upstream
attribution ([NOTICE](NOTICE)) and the AGPL-3.0 license. Participation is covered by the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Before you start

* Open an issue: bug report, feature request or research question. Discuss larger features before
  implementing them.
* Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).
* Read the [architecture overview](docs/architecture/overview.md) and
  [known limitations](docs/limitations.md).

## Setup

Node 20.19+ or 22.12+, Python 3.11 or 3.12, and [uv](https://docs.astral.sh/uv/). No API key is
needed for the core.

```bash
npm run setup            # frontend
npm run setup:backend    # core backend
npm run dev
```

Only for work on the legacy pipeline: `npm run setup:legacy` ([docs](docs/legacy.md)).

## Tests

Run before opening a pull request:

```bash
cd backend && uv run python -m pytest tests -q   # legacy tests are skipped without the extra
cd frontend && npm test && npm run build
```

`npm run test:e2e` in `frontend/` runs the Playwright tests (install its browsers first).

## Guidelines

* Keep `app/engine` free of Flask, I/O-heavy dependencies and legacy imports; the default runtime
  must not import the legacy stack.
* A change to simulation behaviour must keep seeded rule runs deterministic, update
  [the model reference](docs/engine/models.md), and keep the JavaScript demo parity tests passing.
* Schema changes go in a new numbered file in `backend/app/lab/migrations/`.
* For provider changes, include a mocked test and describe any live test separately.
* Add a regression test for bug and security fixes.
* Never commit credentials, uploaded documents, generated logs or private data.
* Do not present synthetic results as verified predictions, and do not add claims, numbers or
  badges that the code or a recorded run does not support.

## Pull requests

Keep them focused, explain what changed and how you verified it, and state what you did not
verify.
