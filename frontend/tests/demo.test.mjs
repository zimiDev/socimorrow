import test from 'node:test'
import assert from 'node:assert/strict'
import { TEMPLATES, toInterventions } from '../public/demo/templates.mjs'
import { runExperiment } from '../public/demo/engine/experiment.mjs'
import { describe, effectSize } from '../public/demo/engine/stats.mjs'
import { CRITERIA, weightedSum, topsis, ranks, tournament, weightSensitivity } from '../public/demo/engine/tournament.mjs'

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`)

test('weighted sum uses direction-adjusted min-max and normalised weights', () => {
  const scores = weightedSum([[10, 4], [20, 8], [15, 6]], [3, 1], ['max', 'min'])
  ;[0.25, 0.75, 0.5].forEach((v, i) => near(scores[i], v))
  assert.deepEqual(weightedSum([[1], [1]], [1], ['max']), [1, 1])
  assert.throws(() => weightedSum([[1]], [0], ['max']))
  assert.throws(() => weightedSum([[1, 2]], [1, -1], ['max', 'max']))
})

test('TOPSIS gives 1 to the dominating and 0 to the dominated alternative', () => {
  const scores = topsis([[9, 1], [3, 5], [6, 3]], [1, 1], ['max', 'min'])
  near(scores[0], 1)
  near(scores[1], 0)
  assert.ok(scores[2] > 0 && scores[2] < 1)
  assert.deepEqual(ranks(scores), [1, 3, 2])
  assert.deepEqual(ranks([1, 1, 0]), [1, 1, 3])
})

test('bootstrap rank stability is deterministic and sums to one', () => {
  const values = [[[1], [2], [3]], [[2], [3], [4]]]
  const a = tournament(values, [1], ['max'], { seed: 4 })
  assert.deepEqual(a, tournament(values, [1], ['max'], { seed: 4 }))
  assert.deepEqual(a.pFirst, [0, 1]) // paired resamples: the second is always ahead
  assert.deepEqual(a.rank, [2, 1])
  const mixed = tournament([[[1], [5]], [[4], [2]]], [1], ['max'])
  near(mixed.pFirst[0] + mixed.pFirst[1], 1)
  assert.ok(mixed.pFirst[0] > 0.2 && mixed.pFirst[1] > 0.2)
})

test('weight sensitivity reports the changes that flip the winner', () => {
  const values = [[[10, 10]], [[0, 0]]]
  assert.deepEqual(weightSensitivity(values, [2, 1], ['max', 'min'], ['gain', 'cost']),
    [{ criterion: 'gain', change: 'ignored', winner: 1 }])
})

test('statistics: t interval and paired effect size', () => {
  const d = describe([1, 2, 3])
  near(d.mean, 2)
  near(d.sd, 1)
  near(d.ci[1], 2 + 4.303 / Math.sqrt(3))
  assert.equal(describe([1]).ci, null)
  const e = effectSize([2, 3, 4], [1, 2, 3])
  near(e.diff, 1)
  near(e.ci[0], 1)
  near(e.hedges_g, 0.8)
})

for (const [key, t] of Object.entries(TEMPLATES)) {
  test(`template ${key} runs: paired seeds, bounded metrics, finite criteria`, () => {
    const design = {
      population: { size: 50, network: { type: t.network }, groups: t.groups.map(g => ({ name: g.name, share: g.share, opinion: { type: 'normal', mean: g.mean, std: g.std } })) },
      scenarios: t.strategies.map(s => ({ name: s.name, interventions: toInterventions(s, 24) })),
      replications: 2,
      baseSeed: t.seed,
      config: { ticks: 24, topic: t.topic }
    }
    let progress = 0
    const { runs } = runExperiment(design, p => { assert.ok(p.done >= progress && p.done <= p.total); progress = p.done })
    assert.equal(runs.length, t.strategies.length * 2)
    assert.equal(progress, runs.length)
    assert.deepEqual(runs.map(r => r.seed).slice(0, 2), [t.seed, t.seed + 1])
    for (const run of runs) {
      assert.equal(run.series.length, 24)
      assert.ok(run.series.every(r => Math.abs(r.mean_opinion) <= 1 && r.variance >= 0))
      assert.ok(CRITERIA.every(c => Number.isFinite(c.get(run))))
    }
  })
}

test('limits are enforced', () => {
  const base = { population: { size: 20 }, scenarios: [{ name: 'a' }], replications: 1 }
  assert.throws(() => runExperiment({ ...base, replications: 11 }))
  assert.throws(() => runExperiment({ ...base, scenarios: [{ name: 'a' }, { name: 'a' }] }))
  assert.throws(() => runExperiment({ ...base, config: { ticks: 100 } }))
})
