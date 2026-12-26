# SociMorrow engine models

Reference for `backend/app/engine/` (version `1.0.0-dev`). Specification:
`docs/architecture/engine-spec.md`.

These are deliberately simple, transparent models of social influence. They have **not been
calibrated or validated against real populations**. Results describe what the model does under its
stated assumptions; they are not forecasts.

## Tick loop

One tick is `clock.tick_hours` (default 1) simulated hours; the run starts at
`clock.start_hour` (default 08:00). Each tick:

1. Expired exposure boosts are dropped, then due interventions are applied.
2. All agents are shuffled; each activates with probability
   `activity x diurnal(hour)` (a value above 1 means "always").
3. Each active agent gets a feed, updates its opinion from it, and its policy picks an action.
4. Actions are applied in activation order; new posts and endorsements are delivered.
5. Metrics are recorded.

The update is **synchronous**: every agent reads the state as it was at step 2. Posts and
endorsements made in a tick can be seen from the next tick. Pause, cancel and checkpoints take
effect between ticks; cancel also interrupts in-flight asynchronous decisions.

`diurnal(h) = 1 + a * cos(2*pi*(h - peak)/24)`, `a = activation.diurnal_amplitude = 0.5`,
`peak = activation.peak_hour = 20`.

## Population

`PopulationSpec(size, groups, demographics, network)`. Group counts use largest-remainder
apportionment of `share`. Distributions are `normal(mean, std)`, `uniform(low, high)`,
`beta(a, b, low, high)` (scaled to `[low, high]`, default the variable's range) or `fixed(value)`;
every draw is clipped to the range (so clipped normals pile up slightly at the bounds).

| Variable | Range | Default distribution |
|---|---|---|
| openness, conformity | [0, 1] | normal(0.5, 0.15) |
| activity | [0, 1] | beta(2, 4) |
| influence | [0, 1] | beta(2, 5) |
| stubbornness | [0, 1] | normal(0.3, 0.15) |
| opinion | [-1, 1] | normal(0, 0.4) |
| confidence | [0, 1] | normal(0.5, 0.15) |

Demographics are categorical `{key: {value: weight}}`. They are labels: no model equation reads
them (a custom policy can). `confidence` is constant during a run.

The population is built from its own seed; `Population.hash` is the SHA-256 of the canonical JSON
of agents and edges. A run works on a copy.

## Networks

Directed follow graphs (`a -> b`: a follows b, so b's posts reach a).

| type | parameters (default) | construction |
|---|---|---|
| `small_world` (default) | k (8), beta (0.1) | ring following k/2 neighbours per side, each edge rewired with probability beta |
| `random` | p, or avg_degree (8) | each ordered pair independently with probability p |
| `scale_free` | m (4), reciprocity (0.3) | each new node follows m nodes chosen by total degree; each follows back with probability `reciprocity` |
| `groups` | p_in (8/n), p_out (1/n) | stochastic block model over population groups |

## Feed

A post enters an agent's inbox when a followee creates it, a followee endorses it, it replies to
the agent's post, or a campaign targets the agent. An agent never receives its own post or one it
has already seen. Posts older than `feed.window` (24) ticks are dropped.

    score = w_recency * 0.5^(age / half_life)
          + w_influence * author_influence
          + w_homophily * (1 - |opinion - stance| / 2)
          + campaign boost + active exposure boosts

Defaults: `w_recency = 1.0`, `w_influence = 0.5`, `w_homophily = 0.5`, `half_life = 6`,
`size = 8`. The top `size` posts (ties: older post id first) are seen.

## Influence (bounded confidence)

Posts in the feed are processed in score order. For opinion `o` and post stance `s`:

    epsilon = eps_min + (eps_max - eps_min) * openness          (0.2 .. 0.8)
    w       = (0.5 + 0.5 * author_influence) * tie
    tie     = 1 if the reader follows the author, else 0.5 (campaign posts: intervention "tie", 0.5)

    if |s - o| < epsilon:                     o += mu * (1 - stubbornness) * w * (s - o)
    elif repulsion and |s - o| > threshold:   o -= mu_repulsion * (1 - stubbornness) * w * (s - o)
    o = clip(o, -1, 1)

Defaults: `mu = 0.15`, `repulsion = false`, `rejection_threshold = 1.2`, `mu_repulsion = 0.05`.

## Behaviour (rule policy)

With `e = |o|` (after the update):

| action | probability |
|---|---|
| post | `base_post (0.08) * (0.5 + influence) * (0.5 + e) * (0.5 + confidence)` |
| reply (needs a feed) | `base_reply (0.10) * (0.5 + openness) * (0.5 + e)` |
| endorse (needs a post within epsilon) | `base_endorse (0.30) * (0.5 + conformity)` |
| ignore | remainder |

If the first three exceed 1 they are normalised. Endorse picks the closest-stance post; reply picks
a random feed post. A new post's stance is `clip(o + N(0, stance_noise = 0.05))`. Text comes from
fixed templates in five stance bins and is marked `generated_by: "template"`. It carries no
information beyond the stance.

**Diffusion:** an endorsement delivers the post to the endorser's followers at hop
`endorser_hop + 1`. A post's `reach` is the number of distinct agents it was delivered to (not
necessarily read); `depth` is the largest hop.

## Interventions

Every intervention has `type`, `tick` and optional `target = {group, fraction, ids}` (`fraction`
takes a seeded random subset of `round(fraction * n)`).

| type | fields (default) | effect |
|---|---|---|
| `shift_opinion` | `delta`, or `toward` + `amount` (0.5) | `o + delta`, or `o + amount*(toward - o)` |
| `set_activity` | `value` or `multiplier` | changes the activity trait, permanently |
| `inject_post` | `stance`, text, influence (1.0), tie (0.5), boost (1.0) | campaign post in the targets' inboxes; "reaches" means delivered, seen when the agent next activates within the window |
| `add_edges` / `remove_edges` | `edges [[follower, followee]]`, or `followee` (targets follow/unfollow it) | changes the network |
| `exposure_boost` | `stance`, tolerance (0.5), boost (1.0), duration (24), extra_slots (0) | for `duration` ticks, targets' posts within `tolerance` of `stance` score higher; optionally a larger feed |

## Agent policies and runtime

`Policy.decide(context, rng) -> Decision`, or an object with `async adecide(context, rng)`.
`AsyncPolicy` runs a blocking policy in a thread. Agents select a policy by `agent.policy`.

* Asynchronous decisions run under a concurrency limit (16) with a per-agent timeout (60 s).
  A timeout becomes `ignore` with `error: "timeout"`. Blocking policies run inline and have no timeout.
* A policy exception fails the run (`on_agent_error="raise"`) or becomes `ignore` (`"ignore"`).
* Decisions are applied in activation order, not completion order.
* Policy output is treated as untrusted: unknown actions and targets outside the feed become
  `ignore`; stance is clipped.
* In the current influence model the policy does not change the agent's own opinion.

## Resource limits

`Limits` (None = unlimited): agents 10 000, ticks 10 000, events 5 000 000, wall seconds 3600
(paused time excluded), LLM calls 1000, tokens 1 000 000, cost none. Exceeding one ends the run as
`cancelled` with a `budget_exceeded` event. Calls are reserved before dispatch; tokens and cost are
known only afterwards, so they can overshoot by the calls already in flight. Cost is whatever the
policy reports; the engine holds no price list.

## Random numbers

PCG32 (XSH-RR 64/32, multiplier `6364136223846793005`), seeded as `pcg32_srandom_r(seed, seq)`
with `seq = 54` by default. Fixtures: `backend/tests/engine/fixtures/pcg32_vectors.json`.

All 64-bit arithmetic is modulo 2^64 (a JS port needs `BigInt` or a two-word implementation).

* `next_u32`: `old = state; state = old*mult + inc; x = ((old>>18) ^ old) >> 27` (low 32 bits);
  `r = old>>59`; return `rotr32(x, r)`.
* `random()`: `next_u32() / 2^32`. `uniform(a,b) = a + (b-a)*random()`.
* `bounded(n)`: `t = (2^32 - n) mod n`; draw `v` until `v >= t`; return `v mod n`.
  `randint(a,b) = a + bounded(b-a+1)`; `choice` indexes with `bounded(len)`.
* `shuffle`: for `i` from `len-1` down to 1: `j = bounded(i+1)`; swap `i`, `j`.
* `weighted_index(w)`: `p = random()*sum(w)`; first index whose running sum exceeds `p`.
* `gauss`: if a spare exists, use it; else `u1 = 1 - random()`, `u2 = random()`,
  `r = sqrt(-2 ln u1)`, return `r cos(2 pi u2)` and keep `r sin(2 pi u2)` as spare.
* `gamma(a)`: Marsaglia-Tsang. For `a < 1`: draw `u = 1 - random()` first, then
  `gamma(a+1) * u^(1/a)`. For `a >= 1`: `d = a - 1/3`, `c = 1/sqrt(9d)`; repeat: `x = gauss()`,
  `v = 1 + c x`; reject if `v <= 0`; `v = v^3`; `u = 1 - random()`; accept `d v` if
  `ln u < x^2/2 + d - d v + d ln v`.
* `beta(a,b) = x/(x+y)` with `x = gamma(a)` then `y = gamma(b)`.
* `splitmix64(x)`: `z = x + 0x9E3779B97F4A7C15; z = (z ^ (z>>30))*0xBF58476D1CE4E5B9;
  z = (z ^ (z>>27))*0x94D049BB133111EB; z ^ (z>>31)`.
* `fork(id)` (strings are hashed with FNV-1a 64 over UTF-8): `child_seed = splitmix64(seed ^
  splitmix64(id))`, `child_seq = splitmix64(child_seed ^ splitmix64(seq))`. It depends only on the
  parent's seed and seq, not on how far the parent has advanced.

Integer outputs are bit-exact across implementations. `gauss`, `gamma` and `beta` call `log`,
`cos`, `sin` and `pow`, whose last bit can differ between math libraries (including between CPython
and a JavaScript engine). **A port therefore cannot promise bit-identical populations when normal
or beta distributions are used.**

## Seed derivation

With `R = PCG32(run_seed)`:

| use | stream |
|---|---|
| activation order and draws | `R.fork("activation")` (stateful, saved in checkpoints) |
| decision of agent index i at tick t | `R.fork("decide").fork(t).fork(i)` |
| targets of the k-th scheduled intervention | `R.fork("intervention").fork(k)` |
| run-end clustering | `R.fork("kmeans")` |
| population / network | `PCG32(pop_seed).fork("population").fork("agents")` / `.fork("network")` |

Experiments: replicate `r` of **every** scenario uses `base_seed + r`; the population is built once
from `population_seed` (default `base_seed`). Scenarios therefore share random numbers within a
replicate, so compare them as paired observations. Scenarios diverge as soon as their states differ.
Variation across replicates reflects run randomness only, not uncertainty about the population or
the model.

## Determinism and its limits

* Rule-based runs with the same population, configuration, interventions, seed, engine version and
  platform produce identical event logs, world state and metrics, including after
  checkpoint and resume (tested).
* `log_hash` is a SHA-256 chain over simulation events. Lifecycle events (checkpoint, pause,
  completion, failure) are excluded and carry no sequence number of their own.
* Bit-identical results across different CPUs, C libraries, Python or numpy versions are not
  guaranteed.
* Language-model policies are **not deterministic**; timeouts also depend on the machine. The
  manifest records `uses_llm` and `deterministic`.
* The JSONL sink is trimmed to the checkpoint tick on resume. Memory contents are stored in the
  checkpoint and reloaded into the backend passed on resume (which is cleared first, so give each
  run its own database).

## Memory

Optional (off by default). Records seen posts and own posts; the policy context receives the five
most recent. `search` is lexical bag-of-words cosine similarity, not semantic retrieval.
Checkpoints embed all memories, so they grow with run length.

## Metrics

Per tick (`kind`: observed = counted in the simulation; heuristic = a summary involving a judgement
call; estimate = approximates something external):

| metric | kind | definition |
|---|---|---|
| mean_opinion, median_opinion, variance | observed | over all agents (population variance) |
| opinion_histogram | observed | 10 equal bins on [-1, 1] |
| share_support / oppose / neutral | heuristic | `o > 0.2`, `o < -0.2`, otherwise |
| bimodality_coefficient | heuristic | `(G1^2+1) / (G2 + 3(n-1)^2/((n-2)(n-3)))` with sample-corrected skewness G1 and excess kurtosis G2; values above about 0.555 (uniform) hint at two modes, but skew can also raise it; null if n < 4 or no spread |
| consensus | heuristic | share within 0.1 of the median |
| posts, replies, endorsements, active_agents | observed | counts this tick |
| reach | observed | new (post, agent) deliveries this tick |
| diffusion_depth | observed | largest endorsement hop so far |
| opinion_change | observed | mean absolute change, including interventions |
| llm_calls, llm_tokens, llm_latency | observed | as reported by policies |
| llm_cost | estimate | as reported by policies |

Run summary: final row, totals, `time_to_consensus` (first tick where consensus >= 0.9, else null;
heuristic) and behaviour clusters (seeded k-means, k = 3, on z-scored per-agent activations, posts,
replies, endorsements, posts seen and total opinion change; heuristic, computed only when a run
completes). Across-replicate statistics belong to the lab analytics layer, not the engine.

## Performance

`backend/benchmarks/engine_bench.py`; results with hardware details are in
`backend/benchmarks/results/`. The benchmarks measure rule-based runs only.
