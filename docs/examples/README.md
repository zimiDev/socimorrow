# Worked examples

Three experiments you can run offline, with no API key:

| Spec | Question |
|---|---|
| [`pricing-decision.json`](pricing-decision.json) | Which way of announcing a price rise leaves the least opposition? |
| [`policy-research.json`](policy-research.json) | How do two outreach styles change support and polarisation? |
| [`product-launch.json`](product-launch.json) | Broad announcement or early adopters first? |

**The results are from a synthetic simulation with an uncalibrated model. They are not forecasts
of real opinion or behaviour**, and they are not evidence about pricing, policy or marketing.
See [limitations](../limitations.md).

## Spec format

A spec file is not a single API document. Each section is the request body of one `/api/lab`
call (reference: [`docs/lab/api.md`](../lab/api.md)):

| Section | Request |
|---|---|
| `workspace` | `POST /workspaces` |
| `experiment` | `POST /experiments`, after adding `workspace_id` |
| `population` | `POST /experiments/<exp>/populations` |
| `scenarios[]` | `POST /experiments/<exp>/scenarios` |
| `hypotheses[]` | `POST /experiments/<exp>/hypotheses`, after replacing `scenario` (a name) with `scenario_id` |

Then `POST .../runs`, poll until every run finishes, `POST .../tournaments` and
`POST .../reports`. [`run_example.py`](run_example.py) does exactly this with the standard library.

## Run one

```bash
cd backend && uv sync && uv run python run.py          # terminal 1, http://127.0.0.1:5001
python docs/examples/run_example.py docs/examples/pricing-decision.json   # terminal 2
```

Each invocation creates a new workspace and experiment in your lab database.

## About the recorded numbers

The tables below are the output of **one synthetic run** of each spec (engine `1.0.0-dev`,
CPython 3.12.16, Linux x86_64, rule-based agents, 300 agents, 48 ticks, 5 replicates per
scenario), made through the API with a temporary database. Running each spec a second time on
the same machine gave the same numbers; other platforms or versions may differ in the last
digits or more. Ids are random on every invocation and are omitted.

`score` is the min-max weighted sum, **relative to the scenarios in that tournament only**: a
score of 1.000 or 0.000 means best or worst of these three, not good or bad in itself. `P(first)`
is the share of bootstrap resamples in which the scenario ranked first. Look at the means and the
confidence intervals before reading anything into a rank.

## 1. Pricing decision

Baseline is a plain notice (a mildly negative campaign post). The alternatives are a cost
explanation and a loyalty discount, modelled as an opinion shift for price-sensitive customers
plus a message. The shift of +0.2 is an **assumption typed into the spec**, so the discount's
effect largely restates that assumption.

| Rank | Scenario | score | P(first) | share_oppose | mean_opinion | variance |
|---|---|---|---|---|---|---|
| 1 | Loyalty discount | 1.000 | 1.00 | 0.3033 | -0.0320 | 0.0846 |
| 2 | Explain the costs | 0.056 | 0.00 | 0.4980 | -0.1137 | 0.1083 |
| 3 | Plain notice (baseline) | 0.012 | 0.00 | 0.5133 | -0.1194 | 0.1069 |

Hypotheses (paired difference in `share_oppose` against the baseline, 95% CI): cost explanation
-0.0153 [-0.0273, -0.0034], *supported (below practical threshold)*; loyalty discount -0.2100
[-0.2367, -0.1833], *supported*. The first is small: about 1.5 percentage points of agents.

## 2. Policy research

All three scenarios turn on `influence.repulsion` with a rejection threshold of 1.0, so a post far
from an agent's opinion can push the agent further away. Whether real people do this, and at what
distance, is a modelling assumption.

| Rank | Scenario | score | P(first) | mean_opinion | variance |
|---|---|---|---|---|---|
| 1 | Factual information | 1.000 | 1.00 | 0.0094 | 0.1639 |
| 2 | No outreach (baseline) | 0.564 | 0.00 | 0.0036 | 0.1684 |
| 3 | Strong advocacy | 0.000 | 0.00 | 0.0006 | 0.1853 |

Hypotheses: information raises `mean_opinion` by 0.0058 [0.0037, 0.0079], *supported (below practical
threshold)*; advocacy
raises `variance` by 0.0169 [0.0136, 0.0201], *supported*. The change in mean opinion is tiny on a
scale from -1 to 1. A consistent direction across seeds is not a meaningful effect size.

## 3. Product launch

| Rank | Scenario | score | P(first) | mean_opinion | reach | variance |
|---|---|---|---|---|---|---|
| 1 | Early adopters first | 0.806 | 0.46 | -0.0008 | 6904.4 | 0.1406 |
| 2 | Broad announcement | 0.782 | 0.54 | -0.0010 | 6937.8 | 0.1406 |
| 3 | No campaign (baseline) | 0.200 | 0.00 | -0.0053 | 6548.8 | 0.1402 |

Both hypotheses come out *supported (below practical threshold)* (differences +0.0044 [0.0017, 0.0070] and +0.0045
[0.0038, 0.0052] in `mean_opinion`), yet this run does **not** separate the two approaches. The
tournament says so itself: the first-ranked scenario came first in only 46% of bootstrap
resamples, fewer than the second (54%), and the report lists that as a counterargument. The
effects are negligible in size. To require a minimum effect, set `min_effect` on the hypothesis.

## Things to try

Change `weight` or add a `threshold` to an objective and post a new tournament (no re-run
needed). Add a [parameter sweep](../lab/api.md) over `influence.mu` to see how much a
conclusion depends on an assumption nobody measured.
