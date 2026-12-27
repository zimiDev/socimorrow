# Decision Lab methodology

**The results describe a synthetic simulation with an uncalibrated model. They are not forecasts
of real opinion or behaviour.** The influence and behaviour models are in
[`docs/engine/models.md`](../engine/models.md).

## Controlled comparison

* All scenarios of an experiment run on one stored population snapshot (verified by its hash).
* Replicate `r` of every scenario uses seed `base_seed + r`.
* A run is compared only if it used the current population, experiment configuration, engine
  version and scenario definition. Editing any of these makes earlier runs stale: they stay
  stored but are left out. If several runs share a scenario and seed, the latest is used.
* Only one agent policy (`rule` or `llm`) is compared at a time: that of the latest completed run.

## Kinds of numbers

`observed`: counted in the simulation. `heuristic`: a summary involving a judgement call
(for example support above 0.2, consensus, behaviour clusters). `estimate`: inferred
(intervals, effects, slopes, risk, cost). Language-model text appears only under
`llm_interpretation` and is never evidence.

## Statistics across replicates

* Mean, sample standard deviation (the between-run variability), minimum and maximum.
* 95% CI: `mean +/- t(0.975, n-1) * sd / sqrt(n)`; none if `n < 2`. The Student t quantile is
  computed from the incomplete beta function (no SciPy).
* Effect against the baseline: mean of the within-seed differences with its t interval.
* Hedges' g: `(mean1 - mean2) / pooled_sd * (1 - 3 / (4(n1+n2) - 9))`, using the independent-groups
  pooled SD. It ignores the pairing; read it with the paired interval. None without spread.
  Caveat: g is standardised by run-to-run variation of the simulation, not by real-world
  variation; large g can accompany tiny absolute differences. Read the absolute difference first.
* Intervals are `estimate` whatever the kind of the values (`ci_kind` in the API). When all
  replicates are equal the interval has zero width; it is flagged (`no_variation`, shown as "no
  run-to-run variation; add replicates or vary seeds") because it does not mean certainty.
* Dynamics: mean and CI per tick. Behaviour clusters are matched across replicates by size rank,
  which is approximate.
* Intervals reflect seed-to-seed variation only. No correction is made for multiple comparisons.

## Hypotheses

For each target scenario, on the paired difference (sign flipped for `decrease`):
**supported** if the whole 95% CI is above `min_effect`; **not supported** if it is wholly below
`min_effect` (or at or below zero when `min_effect` is 0); otherwise **inconclusive**, including
when there are fewer than two paired replicates.

With many shared seeds even a negligible difference can have an interval above zero. So when a
hypothesis has no minimum effect (`min_effect` 0, the default) and the mean difference is below a
practical threshold, the outcome reads **supported (below practical threshold)**. The thresholds
are judgement calls, not validated effect sizes: 0.02 for mean and median opinion, the three
shares, consensus and the bimodality coefficient; 0.01 for variance; 5% of the baseline mean for
every other metric. Each outcome records `practical_threshold`. Set `min_effect` to use your own
bar instead.

## Sensitivity

One-at-a-time: scenarios that differ from the reference in exactly one parameter, with identical
interventions. For each, the least-squares slope of replicate means against the parameter value,
and the range (largest minus smallest mean). It does not capture interactions or non-linearity.

## Decision tournament

Strategies are scenarios; only seeds completed by all of them are used.

1. Mean of each objective metric per strategy.
2. Min-max normalisation across strategies, 1 = best (direction aware). A metric that is equal for
   all strategies scores 1 for all. Scores are relative to the strategies in the tournament:
   adding or removing one can change them.
3. **Weighted sum** with weights scaled to 1. This is the primary ranking.
4. **TOPSIS** on the same min-max matrix times the weights (not the textbook vector
   normalisation): closeness `d_worst / (d_ideal + d_worst)` with Euclidean distances. Reported as
   a second opinion.
5. **Thresholds**: a strategy whose mean is below (maximize) or above (minimize) its threshold is
   infeasible and ranks after all feasible ones. If none is feasible, none is recommended.
6. **Bootstrap**: replicate indices are resampled with replacement (default 1000 times, seeded
   PCG32, the same indices for every strategy), then normalised and ranked again. Reported: the
   probability of each rank. With few replicates this understates uncertainty.
7. **Downside risk**: the worst replicate and the mean of the worst `ceil(0.2 n)` replicates per
   objective, and the same for a per-replicate weighted score scaled with the bounds of the means
   (so it can leave [0, 1]).
8. **Trade-offs**: pairwise dominance on the means.
9. **Counterarguments**, generated by rule: objectives where another strategy beats the winner
   (and whether the paired CI excludes zero), conflicting objectives, a changed winner when one
   weight moves by 20% either way, P(first) below 0.8, fewer than 5 replicates, violated thresholds.

Every recommendation and counterargument lists metric or run ids, resolvable at
`/api/lab/evidence/<id>`.

## Reproducibility

Rule-based runs with the same snapshot, configuration, interventions, seed, engine version and
platform give identical event logs and metrics, also after pause/resume or crash recovery
(tested). Each run manifest records these with the Python version and git commit. The inputs of a
run are frozen when it is created.

## Language-model agents

With `agent_policy: "llm"` (or a group with `policy: "llm"`), a provider chooses action, stance and
post text as strict JSON; reply and endorse targets are picked from the feed, and opinions still
follow the influence model. An invalid reply, provider error or spent call/token/cost budget falls
back to the rule policy; fallbacks are counted in the run's `usage`. A cost budget with an unpriced
model permits one call, then falls back. These runs are not reproducible and are marked so.
The offline provider only produces placeholders, so such runs are refused (409) while it is the
active provider.
