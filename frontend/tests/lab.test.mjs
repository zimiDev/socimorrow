import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createLabApi } from '../src/api/labClient.js'
import {
  binRows, dominanceMatrix, downsample, dynamicsSeries, formatNumber, histogram, interventionSpec,
  opinionShares, parseValues, runActions, scenarioStyles, tornadoRows, BASELINE_STYLE, SERIES_STYLES
} from '../src/utils/labData.js'

const fx = JSON.parse(readFileSync(new URL('../e2e/lab-fixtures.json', import.meta.url), 'utf8'))

const recorder = (reply = () => ({ success: true, data: {} })) => {
  const calls = []
  const method = (name) => async (url, a, b) => {
    calls.push({ name, url, a, b })
    return reply(url, a)
  }
  return { calls, http: { get: method('get'), post: method('post'), patch: method('patch'), delete: method('delete') } }
}

test('ids are percent-encoded into paths', async () => {
  const { calls, http } = recorder()
  const api = createLabApi(http)
  await api.experiment('a/../b?x#y')
  await api.evidence('met_1/2')
  await api.controlRun('run_1', 'pause/../x')
  assert.deepEqual(calls.map((c) => c.url), [
    '/api/lab/experiments/a%2F..%2Fb%3Fx%23y',
    '/api/lab/evidence/met_1%2F2',
    '/api/lab/runs/run_1/pause%2F..%2Fx'
  ])
})

test('paged lists follow offset until total', async () => {
  const { calls, http } = recorder((url, config) => ({ data: { items: [config.params.offset, config.params.offset + 1].slice(0, 5 - config.params.offset), total: 5 } }))
  assert.deepEqual(await createLabApi(http).runs('exp_1'), [0, 1, 2, 3, 4])
  assert.deepEqual(calls.map((c) => c.a.params.offset), [0, 2, 4])
})

test('writes send a JSON object and unwrap data', async () => {
  const { calls, http } = recorder(() => ({ success: true, data: { id: 'x' } }))
  const api = createLabApi(http)
  assert.deepEqual(await api.archiveExperiment('exp_1'), { id: 'x' })
  assert.deepEqual(calls[0].a, {})
  await api.events('run_1', 42)
  assert.deepEqual(calls[1].a.params, { cursor: 42, limit: 2000 })
})

test('a failed download surfaces the server message from the blob body', async () => {
  const http = { get: async () => { throw Object.assign(new Error('Request failed'), { response: { data: new Blob([JSON.stringify({ success: false, error: 'Too many requests' })]) } }) } }
  await assert.rejects(createLabApi(http).exportExperiment('exp_1', 'zip'), { message: 'Too many requests' })
})

test('dynamics series come from the comparison with CI bounds', () => {
  const series = dynamicsSeries(fx.compare, 'mean_opinion')
  assert.equal(series.length, fx.compare.scenarios.length)
  const source = fx.compare.scenarios[0].dynamics.series
  assert.equal(series[0].points.length, source.length)
  assert.deepEqual(series[0].points[0], { x: source[0].tick, y: source[0].mean_opinion.mean, lo: source[0].mean_opinion.ci95[0], hi: source[0].mean_opinion.ci95[1] })
  assert.equal(series[0].color, BASELINE_STYLE.color)
  assert.equal(series[1].color, SERIES_STYLES[0].color)
})

test('scenario styles follow the entity and never cycle colours', () => {
  const list = Array.from({ length: 10 }, (_, i) => ({ id: `s${i}`, baseline: i === 0 }))
  const styles = scenarioStyles(list)
  assert.equal(new Set([1, 2, 3, 4, 5, 6].map((i) => styles[`s${i}`].color)).size, 6)
  assert.equal(styles.s7.color, styles.s9.color)
})

test('downsampling keeps endpoints, size and spikes', () => {
  const points = Array.from({ length: 1000 }, (_, x) => ({ x, y: x === 500 ? 10 : 0 }))
  const out = downsample(points, 50)
  assert.equal(out.length, 50)
  assert.equal(out[0].x, 0)
  assert.equal(out.at(-1).x, 999)
  assert.ok(out.some((p) => p.y === 10))
  assert.equal(downsample(points.slice(0, 10), 50).length, 10)
})

test('histogram counts every value in range, including the edges', () => {
  assert.deepEqual(histogram([-1, -0.01, 0, 1, 2], 4), [1, 1, 1, 1])
  assert.equal(histogram(fx.agents.items.map((a) => a.opinion)).reduce((a, b) => a + b), fx.agents.items.length)
  assert.equal(binRows([1, 2])[1].label, '0 … 1')
})

test('tornado rows are centred on the reference and sorted by range', () => {
  const rows = tornadoRows(fx.sensitivity, 'mean_opinion')
  assert.equal(rows[0].parameter, 'influence.mu')
  assert.ok(rows[0].low <= 0 && rows[0].high >= 0)
  assert.ok(Math.abs(rows[0].high - rows[0].low - rows[0].range) < 1e-9)
  assert.deepEqual(tornadoRows(fx.sensitivity, 'unknown'), [])
})

test('dominance is mirrored', () => {
  const cells = dominanceMatrix([{ a: 'x', b: 'y', relation: 'b_dominates' }])
  assert.equal(cells.x.y, 'worse')
  assert.equal(cells.y.x, 'better')
})

test('form helpers build strict API values', () => {
  assert.deepEqual(interventionSpec({ type: 'inject_post', tick: '3', stance: '0.5', text: '', group: 'a', fraction: '' }), { type: 'inject_post', tick: 3, stance: 0.5, target: { group: 'a' } })
  assert.deepEqual(interventionSpec({ type: 'shift_opinion', tick: 1, delta: 0.2, stance: 9, group: '', fraction: 0.5 }), { type: 'shift_opinion', tick: 1, delta: 0.2, target: { fraction: 0.5 } })
  assert.deepEqual(parseValues('0.1, 0.4,'), [0.1, 0.4])
  assert.equal(parseValues('0.1, a'), null)
  assert.equal(parseValues(''), null)
  assert.equal(formatNumber(null), '—')
  assert.equal(formatNumber(0.123456), '0.1235')
  assert.equal(opinionShares({ share_support: 0.25, share_oppose: 0.25 }).neutral, 0.5)
})

test('run controls depend on status', () => {
  assert.deepEqual(runActions({ status: 'running' }), ['pause', 'cancel'])
  assert.deepEqual(runActions({ status: 'paused' }), ['resume', 'cancel'])
  assert.deepEqual(runActions({ status: 'running', requested: 'pause' }), ['cancel'])
  assert.deepEqual(runActions({ status: 'completed' }), [])
})

test('a zero-width interval is not shown as certainty', async () => {
  const { formatCi, NO_VARIATION } = await import('../src/utils/labData.js')
  assert.equal(formatCi([0.5, 0.5]), NO_VARIATION)
  assert.equal(formatCi([0.4, 0.6]), '[0.4, 0.6]')
  assert.equal(formatCi(null), '—')
})
