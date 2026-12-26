# SociMorrow browser demo

A static page that runs the experiment workflow (design, population, strategies, replicated runs,
results, Decision Tournament) entirely in the browser. No server, API key or network request.

**Synthetic simulation — not a forecast of real people.**

```bash
python -m http.server 8080 --directory frontend/public   # then open http://localhost:8080/demo/
```

It is also served at `/demo/` by the app. ES modules and a Web Worker are required, so opening
`index.html` from the file system does not work. The logo is loaded from `./icon.svg`.

## Faithful parts

`engine/` ports `backend/app/engine/`: PCG32, population builder, the four network generators, the
rule policy, bounded-confidence influence with optional repulsion, feed selection and diffusion,
interventions, per-tick metrics, the synchronous tick loop and the scenarios x replicates runner
(shared population, seed `base + r`). `frontend/tests/demo_engine.test.mjs` checks the PCG32 vectors
and compares runs with results produced by the Python engine
(`frontend/tests/fixtures/engine_parity.json`): counts match exactly, floats within 1e-9. The
tolerance covers `log`, `cos`, `sin` and `pow`, whose last bit may differ between runtimes, so exact
parity is not guaranteed for every seed or platform.

## Reduced or different

- Rule-based agents only: no LLM agents, providers, budgets or agent memory.
- No event log or log hash, checkpoints, pause/resume, persistence or manifest.
- Limits: 1000 agents, 72 ticks, 10 replicates, 4 strategies, 4 groups.
- No demographics, custom trait distributions in the page, `add_edges`/`remove_edges`,
  behaviour clusters or parameter sweeps.
- The repulsion option exists in the engine port but is not exposed in the page.
- Run statistics (t intervals, paired difference, Hedges' g) and the tournament (min-max weighted
  sum, TOPSIS, 1000-sample paired bootstrap, one-weight-at-a-time sensitivity) are implemented
  here; they are not a port of a Python module.
- "Intervention effort" is an assumed cost proxy (agents targeted x intervention strength), not a
  measurement.
