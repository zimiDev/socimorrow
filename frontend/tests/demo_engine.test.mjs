import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { PCG32 } from '../public/demo/engine/rng.mjs'
import { buildPopulation } from '../public/demo/engine/population.mjs'
import { simulate } from '../public/demo/engine/simulation.mjs'

const read = path => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'))
const vectors = read('../../backend/tests/engine/fixtures/pcg32_vectors.json').vectors
const parity = read('./fixtures/engine_parity.json')

const close = (actual, expected, tolerance, label) => {
  assert.equal(actual.length, expected.length, label)
  actual.forEach((v, i) => assert.ok(Math.abs(v - expected[i]) <= tolerance * Math.max(1, Math.abs(expected[i])), `${label}[${i}]: ${v} vs ${expected[i]}`))
}

test('PCG32 matches the Python vectors (integers exact, floats within 1e-12)', () => {
  for (const v of vectors) {
    const draw = (method, count) => { const rng = new PCG32(v.seed, v.seq); return Array.from({ length: count }, () => method(rng)) }
    assert.deepEqual(draw(r => r.nextU32(), v.next_u32.length), v.next_u32)
    assert.deepEqual(draw(r => r.bounded(1000), v.bounded_1000.length), v.bounded_1000)
    const items = Array.from({ length: 20 }, (_, i) => i)
    new PCG32(v.seed).shuffle(items)
    assert.deepEqual(items, v.shuffle_range20)
    for (const [key, id] of [['fork_7_next_u32', 7], ['fork_decide_next_u32', 'decide']]) {
      const rng = new PCG32(v.seed).fork(id)
      assert.deepEqual(v[key].map(() => rng.nextU32()), v[key])
    }
    close(draw(r => r.random(), v.random.length), v.random, 1e-12, 'random')
    close(draw(r => r.gauss(), v.gauss.length), v.gauss, 1e-12, 'gauss')
    close(draw(r => r.beta(2, 5), 5), v.beta_2_5, 1e-12, 'beta_2_5')
    close(draw(r => r.beta(0.5, 0.5), 5), v['beta_0.5_0.5'], 1e-12, 'beta_0.5_0.5')
  }
})

// Counts must match exactly. Floats get 1e-9 because log/cos/sin/pow may differ
// in the last bit between CPython's libm and the JavaScript engine.
for (const c of parity.cases) {
  test(`parity with the Python engine: ${c.name}`, () => {
    const population = buildPopulation(c.population, c.seed)
    const e = c.expected
    assert.equal(population.network.edgeCount, e.edges)
    close(population.agents.slice(0, 5).map(a => a.opinion), e.initial_opinions, 1e-12, 'initial opinions')
    const overrides = { ticks: c.ticks }
    if (c.config.influence) overrides.influence = { repulsion: c.config.influence.repulsion, rejectionThreshold: c.config.influence.rejection_threshold }
    const { series, summary } = simulate(population, overrides, { seed: c.seed, interventions: c.interventions })
    assert.deepEqual(series.map(r => r.posts), e.posts_by_tick)
    assert.deepEqual(series.map(r => r.active_agents), e.active_by_tick)
    assert.deepEqual(summary.totals, e.totals)
    assert.deepEqual(summary.final.opinion_histogram, e.final.opinion_histogram)
    assert.equal(summary.final.diffusion_depth, e.final.diffusion_depth)
    close(series.map(r => r.mean_opinion), e.mean_by_tick, 1e-9, 'mean by tick')
    const keys = ['mean_opinion', 'median_opinion', 'variance', 'bimodality_coefficient', 'consensus']
    close(keys.map(k => summary.final[k]), keys.map(k => e.final[k]), 1e-9, 'final')
  })
}

test('same seed reproduces a run, another seed does not', () => {
  const population = buildPopulation({ size: 60 }, 3)
  const run = seed => simulate(population, { ticks: 12 }, { seed, record: true })
  assert.deepEqual(run(5), run(5))
  assert.notDeepEqual(run(5).series, run(6).series)
  assert.deepEqual(buildPopulation({ size: 60 }, 3).agents, population.agents)
})

test('a run never mutates the shared population and keeps opinions bounded', () => {
  const population = buildPopulation({ size: 40 }, 1)
  const before = JSON.stringify(population.agents)
  const r = simulate(population, { ticks: 8 }, { seed: 1, record: true, interventions: [{ type: 'shift_opinion', tick: 1, delta: 5 }, { type: 'set_activity', tick: 1, value: 1 }] })
  assert.equal(JSON.stringify(population.agents), before)
  assert.ok(r.trajectories.every(t => t.length === 9 && t.every(o => Math.abs(o) <= 1)))
  assert.throws(() => simulate(population, { ticks: 73 }))
  assert.throws(() => simulate(population, { ticks: 4 }, { interventions: [{ type: 'bad', tick: 0 }] }))
  assert.throws(() => buildPopulation({ size: 1001 }, 1))
})
