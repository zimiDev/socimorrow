import { TEMPLATES, toInterventions } from './templates.mjs'
import { buildPopulation, TRAITS } from './engine/population.mjs'
import { histogram, mean } from './engine/metrics.mjs'
import { LIMITS } from './engine/config.mjs'
import { describe, effectSize } from './engine/stats.mjs'
import { CRITERIA, tournament, weightSensitivity } from './engine/tournament.mjs'
import { SERIES, lineChart, histogramChart, intervalChart, niceRange } from './charts.mjs'

const $ = id => document.getElementById(id)
const DISCLAIMER = 'Synthetic simulation — not a forecast of real people'
const TYPES = { none: 'No intervention', campaign: 'Campaign messages', shift: 'Opinion shift (assumed effect)', activity: 'Activity boost' }
const STRENGTH = {
  campaign: { label: 'Message stance (-1 to 1)', min: -1, max: 1, step: 0.05, initial: 0.5 },
  shift: { label: 'Opinion change (-1 to 1)', min: -1, max: 1, step: 0.05, initial: 0.2 },
  activity: { label: 'Activity multiplier (0 to 5)', min: 0, max: 5, step: 0.1, initial: 2 }
}
const DEFAULT_WEIGHTS = { mean_opinion: 3, share_support: 2, share_oppose: 2, variance: 2, engagement: 1, effort: 1 }

let state, result = null, worker = null, previewRows = 10, agentRows = 25, selected = null

function h (tag, props = {}, ...children) {
  const node = document.createElement(tag)
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v)
    else if (k in node && k !== 'list') node[k] = v
    else node.setAttribute(k, v)
  }
  node.append(...children.filter(c => c !== null && c !== undefined))
  return node
}
const table = (id, head, rows) => $(id).replaceChildren(
  h('thead', {}, h('tr', {}, ...head.map(t => h('th', { scope: 'col' }, t)))),
  h('tbody', {}, ...rows))
const row = (first, cells) => h('tr', {}, h('th', { scope: 'row' }, first), ...cells.map(c => (c instanceof Node ? c : h('td', {}, c))))
const num = (v, d = 3) => (v === null || v === undefined ? '—' : v.toFixed(d))
const signed = (v, d = 3) => (v >= 0 ? '+' : '') + v.toFixed(d)
const clamp = (v, min, max, fallback) => (Number.isFinite(v) ? Math.min(max, Math.max(min, v)) : fallback)
const digits = c => (c.id === 'engagement' || c.id === 'effort' ? 1 : 3)

function field (label, value, onchange, attrs = {}) {
  return h('label', {}, label, h('input', { ...attrs, value: String(value), onchange: e => onchange(e.target) }))
}
function number (label, object, key, { min, max, step = 1 }, after) {
  return field(label, object[key], input => {
    object[key] = clamp(input.valueAsNumber, min, max, object[key])
    if (step === 1) object[key] = Math.round(object[key])
    input.value = object[key]
    after()
  }, { type: 'number', min, max, step })
}
function select (label, options, value, onchange) {
  const node = h('select', { onchange: e => onchange(e.target.value) }, ...options.map(([v, t]) => h('option', { value: v }, t)))
  node.value = value
  return h('label', {}, label, node)
}

// ---------------------------------------------------------------- design

function load (key) {
  cancelRun()
  state = { template: key, ...structuredClone(TEMPLATES[key]), weights: { ...DEFAULT_WEIGHTS }, method: 'weighted' }
  result = null
  selected = null
  previewRows = 10
  for (const id of ['question', 'objective', 'topic', 'size', 'network', 'seed', 'ticks', 'replicates']) $(id).value = state[id]
  for (const b of $('templates').children) b.setAttribute('aria-pressed', String(b.dataset.key === key))
  $('progress').value = 0
  $('status').textContent = 'Ready'
  for (const node of document.querySelectorAll('.filled')) node.hidden = true
  for (const node of document.querySelectorAll('.empty')) node.hidden = false
  renderGroups()
  renderStrategies()
  renderPreview()
}

const changed = () => { if (result) for (const node of document.querySelectorAll('.stale')) node.hidden = false }

const spec = () => ({
  size: state.size,
  network: { type: state.network },
  groups: state.groups.map(g => ({ name: g.name, share: g.share, opinion: { type: 'normal', mean: g.mean, std: g.std } }))
})

function renderGroups () {
  const update = () => { changed(); renderPreview(); renderStrategies() }
  $('groups').replaceChildren(...state.groups.map((g, i) => h('div', { className: 'row', role: 'group', 'aria-label': `Group ${i + 1}` },
    field('Group name', g.name, input => {
      const name = input.value.trim()
      if (!name || state.groups.some(o => o !== g && o.name === name)) { input.value = g.name; return }
      for (const s of state.strategies) if (s.group === g.name) s.group = name
      g.name = name
      update()
    }, { maxLength: 30 }),
    number('Share (relative)', g, 'share', { min: 0.05, max: 100, step: 0.05 }, update),
    number('Opinion mean (-1 to 1)', g, 'mean', { min: -1, max: 1, step: 0.05 }, update),
    number('Opinion spread (SD)', g, 'std', { min: 0, max: 1, step: 0.05 }, update),
    h('button', {
      type: 'button', className: 'secondary', disabled: state.groups.length === 1, 'aria-label': `Remove group ${g.name}`,
      onclick: () => {
        state.groups.splice(i, 1)
        for (const s of state.strategies) if (s.group === g.name) s.group = ''
        renderGroups()
        update()
      }
    }, 'Remove'))))
  $('add-group').disabled = state.groups.length >= LIMITS.maxGroups
}

function renderPreview () {
  let population
  try {
    population = buildPopulation(spec(), state.seed)
    $('population-error').textContent = ''
  } catch (error) {
    $('population-error').textContent = error.message
    return
  }
  const agents = population.agents
  const opinions = agents.map(a => a.opinion)
  const summary = `${agents.length} synthetic agents, ${population.network.edgeCount} follow links. Initial mean opinion ${signed(mean(opinions), 2)}; ${opinions.filter(o => o > 0.2).length} support, ${opinions.filter(o => o < -0.2).length} oppose.`
  $('preview-summary').textContent = summary
  histogramChart($('preview-chart'), histogram(opinions), { label: `Initial opinion histogram. ${summary}` })
  table('preview-table', ['Agent', 'Group', 'Opinion', 'Confidence', ...TRAITS.map(t => t[0].toUpperCase() + t.slice(1))],
    agents.slice(0, previewRows).map(a => row(a.id, [a.group, num(a.opinion, 2), num(a.confidence, 2), ...TRAITS.map(t => num(a.traits[t], 2))])))
  $('preview-more').hidden = previewRows >= agents.length
}

function renderStrategies () {
  $('strategy-list').replaceChildren(...state.strategies.map((s, i) => {
    const card = h('div', { className: 'card', role: 'group', 'aria-label': i ? `Alternative ${i}` : 'Baseline' },
      h('h3', {}, i ? `Alternative ${i}` : 'Baseline'),
      h('div', { className: 'wide' }, field('Strategy name', s.name, input => {
        const name = input.value.trim()
        if (!name || state.strategies.some(o => o !== s && o.name === name)) input.value = s.name
        else { s.name = name; changed() }
      }, { maxLength: 40 })))
    if (i === 0) {
      card.append(h('p', { className: 'fine wide' }, 'No intervention: the population interacts on its own.'))
      return card
    }
    card.append(select('Intervention', Object.entries(TYPES).filter(([k]) => k !== 'none'), s.type, v => {
      s.type = v
      s.strength = STRENGTH[v].initial
      changed()
      renderStrategies()
    }),
    select('Target group', [['', 'Everyone'], ...state.groups.map(g => [g.name, g.name])], s.group, v => { s.group = v; changed() }),
    number('Reach (% of target)', s, 'reach', { min: 0, max: 100, step: 5 }, changed),
    number(STRENGTH[s.type].label, s, 'strength', STRENGTH[s.type], changed),
    number('Timing: start tick', s, 'tick', { min: 0, max: LIMITS.maxTicks - 1 }, changed))
    if (s.type === 'campaign') card.append(number('Messages (1–6)', s, 'messages', { min: 1, max: 6 }, changed))
    card.append(h('button', {
      type: 'button', className: 'secondary wide', 'aria-label': `Remove ${s.name}`,
      onclick: () => { state.strategies.splice(i, 1); changed(); renderStrategies() }
    }, 'Remove'))
    return card
  }))
  $('add-strategy').disabled = state.strategies.length >= LIMITS.maxStrategies
}

// ---------------------------------------------------------------- run

function cancelRun () {
  if (!worker) return
  worker.terminate()
  worker = null
  $('start').disabled = false
  $('cancel').disabled = true
}

function startRun () {
  cancelRun()
  const design = {
    population: spec(),
    scenarios: state.strategies.map(s => ({ name: s.name, interventions: toInterventions(s, state.ticks) })),
    replications: state.replicates,
    baseSeed: state.seed,
    config: { ticks: state.ticks, topic: state.topic }
  }
  const snapshot = structuredClone(state)
  worker = new Worker(new URL('./worker.mjs', import.meta.url), { type: 'module' })
  $('start').disabled = true
  $('cancel').disabled = false
  $('progress').value = 0
  $('status').textContent = 'Building the population…'
  const fail = message => { cancelRun(); $('status').textContent = `Failed: ${message}` }
  worker.onerror = event => fail(event.message || 'the worker could not start')
  worker.onmessage = ({ data }) => {
    if (data.type === 'progress') {
      $('progress').value = data.done / data.total
      $('status').textContent = `Running “${data.scenario}”, replicate ${data.replicate + 1} of ${design.replications}, tick ${data.tick} of ${data.ticks}`
    } else if (data.type === 'error') fail(data.message)
    else {
      cancelRun()
      result = { design, snapshot, ...data }
      $('progress').value = 1
      $('status').textContent = `Completed · ${data.runs.length} runs (${design.scenarios.length} strategies × ${design.replications} replicates)`
      renderResults()
    }
  }
  worker.postMessage(design)
}

// ---------------------------------------------------------------- results

const names = () => result.design.scenarios.map(s => s.name)
const runsOf = name => result.runs.filter(r => r.scenario === name)

function band (name, key) {
  const runs = runsOf(name)
  const stats = runs[0].series.map((_, t) => describe(runs.map(r => r.series[t][key])))
  return {
    values: stats.map(s => s.mean),
    low: stats.map(s => s.ci?.[0] ?? s.mean),
    high: stats.map(s => s.ci?.[1] ?? s.mean)
  }
}

function renderTimeSeries () {
  const make = key => names().map((name, i) => ({ name, style: SERIES[i], ...band(name, key) }))
  for (const [id, key, what, floor, ceil] of [['evolution', 'mean_opinion', 'Mean opinion', -1, 1], ['polarization', 'variance', 'Opinion variance', 0, 1]]) {
    const series = make(key)
    const summary = `${what} at the final tick: ${series.map(s => `${s.name} ${num(s.values.at(-1))} (from ${num(s.values[0])} at tick 1)`).join('; ')}.`
    lineChart($(id), series, { label: `${what} over time per strategy. ${summary}`, domain: niceRange(series.flatMap(s => [...s.low, ...s.high]), 0.02, floor, ceil) })
    $(`${id}-summary`).textContent = summary
  }
  const series = make('mean_opinion')
  table('evolution-table', ['Tick', ...series.map(s => `${s.name} (observed mean)`)],
    series[0].values.map((_, t) => row(String(t + 1), series.map(s => num(s.values[t])))))
}

function renderDistribution () {
  const counts = names().map(name => {
    const runs = runsOf(name)
    return runs[0].summary.final.opinion_histogram.map((_, b) => mean(runs.map(r => r.summary.final.opinion_histogram[b])))
  })
  const max = Math.ceil(Math.max(...counts.flat()))
  const nodes = names().map((name, i) => h('div', {}, h('strong', {}, name), h('div', { className: 'chart' }), h('p', { className: 'summary' })))
  $('distribution').replaceChildren(...nodes)
  nodes.forEach((node, i) => {
    const runs = runsOf(names()[i])
    const share = key => (mean(runs.map(r => r.summary.final[key])) * 100).toFixed(0)
    const text = `${share('share_support')}% support, ${share('share_neutral')}% neutral, ${share('share_oppose')}% oppose (estimate, ±0.2 thresholds).`
    node.lastChild.textContent = text
    histogramChart(node.children[1], counts[i], { label: `Final opinions, ${names()[i]}. ${text}`, color: SERIES[i].color, max })
  })
}

function effects () {
  const value = name => runsOf(name).map(r => r.summary.final.mean_opinion)
  const [base, ...rest] = names()
  return rest.map(name => ({ name, ...effectSize(value(name), value(base)) }))
}

function renderEffects () {
  const rows = effects()
  if (!rows.length) {
    $('effects').replaceChildren(h('p', { className: 'fine' }, 'Add an alternative to compare with the baseline.'))
    $('effects-table').replaceChildren()
    return
  }
  intervalChart($('effects'), rows.map((r, i) => ({ name: r.name, value: r.diff, ci: r.ci, style: SERIES[i + 1] })),
    { label: `Difference in final mean opinion versus baseline. ${rows.map(r => `${r.name}: ${signed(r.diff)}`).join('; ')}` })
  table('effects-table', ['Alternative', 'Difference (estimate)', '95% CI (estimate)', "Hedges' g (estimate)", 'Reading'],
    rows.map(r => row(r.name, [signed(r.diff), r.ci ? `${signed(r.ci[0])} to ${signed(r.ci[1])}` : 'needs 2+ replicates', num(r.hedges_g, 2),
      !r.ci ? 'single run' : r.ci[0] <= 0 && r.ci[1] >= 0 ? 'interval includes 0' : r.diff > 0 ? 'higher than baseline' : 'lower than baseline'])))
}

function renderAgents () {
  const strategy = $('inspect-strategy').value
  const group = $('inspect-group').value
  const run = runsOf(strategy)[0]
  const all = result.agents.map((a, i) => ({ a, i })).filter(({ a }) => !group || a.group === group)
  table('agent-table', ['Agent', 'Group', 'Start', 'End', 'Change', 'Posts', 'Replies', 'Endorsed', 'Seen'],
    all.slice(0, agentRows).map(({ a, i }) => {
      const t = run.trajectories[i], s = run.stats[i]
      const pick = () => { selected = i; renderAgents() }
      const tr = h('tr', { className: 'selectable', onclick: pick, 'aria-selected': String(selected === i) },
        h('th', { scope: 'row' }, h('button', { type: 'button', className: 'secondary', id: `pick-${i}`, 'aria-label': `Show trajectory of agent ${a.id}`, onclick: e => { e.stopPropagation(); pick(); $(`pick-${i}`).focus() } }, a.id)),
        ...[a.group, num(t[0], 2), num(t.at(-1), 2), signed(t.at(-1) - t[0], 2), s.posts, s.replies, s.endorsements, s.seen].map(v => h('td', {}, String(v))))
      return tr
    }))
  $('agents-more').hidden = agentRows >= all.length
  renderTrajectory()
}

function renderTrajectory () {
  if (selected === null) return
  const strategy = $('inspect-strategy').value
  const index = names().indexOf(strategy)
  const agent = result.agents[selected]
  const series = [{ name: strategy, style: SERIES[index], values: runsOf(strategy)[0].trajectories[selected] }]
  if (index > 0) series.unshift({ name: names()[0], style: SERIES[0], values: runsOf(names()[0])[0].trajectories[selected] })
  const post = runsOf(strategy)[0].lastPost[selected]
  const chart = h('div', { className: 'chart' })
  const summary = `Agent ${agent.id} (${agent.group}): ${series.map(s => `${s.name} ${num(s.values[0], 2)} → ${num(s.values.at(-1), 2)}`).join('; ')}.`
  $('trajectory').replaceChildren(
    h('h3', {}, `Trajectory of ${agent.id} `, h('span', { className: 'tag' }, 'observed, synthetic agent')),
    chart,
    h('p', { className: 'summary' }, summary),
    h('p', { className: 'fine' }, TRAITS.map(t => `${t} ${num(agent.traits[t], 2)}`).join(' · ')),
    h('p', { className: 'fine' }, post ? `Last template post (tick ${post.tick + 1}, stance ${num(post.stance, 2)}): “${post.text}”` : 'This agent never posted in this run.'))
  lineChart(chart, series, { label: summary, xLabel: 'step', domain: niceRange(series.flatMap(s => s.values), 0.05, -1, 1), height: 200 })
}

function renderResults () {
  for (const node of document.querySelectorAll('.filled')) node.hidden = false
  for (const node of document.querySelectorAll('.empty, .stale')) node.hidden = true
  const { design, snapshot } = result
  $('run-description').textContent = `${snapshot.question} — ${design.population.size} synthetic agents, ${design.config.ticks} ticks, ${design.replications} replicate(s) per strategy, seed ${design.baseSeed}.`
  $('legend').replaceChildren(...names().map((name, i) => {
    const swatch = document.createElement('span')
    swatch.innerHTML = `<svg width="28" height="8" aria-hidden="true"><line x1="0" y1="4" x2="28" y2="4" stroke="${SERIES[i].color}" stroke-width="3" stroke-dasharray="${SERIES[i].dash}"/></svg>`
    return h('li', {}, swatch, i ? name : `${name} (baseline)`)
  }))
  selected = null
  agentRows = 25
  $('inspect-strategy').replaceChildren(...names().map(n => h('option', { value: n }, n)))
  $('inspect-strategy').value = names()[Math.min(1, names().length - 1)]
  $('inspect-group').replaceChildren(h('option', { value: '' }, 'All groups'), ...design.population.groups.map(g => h('option', { value: g.name }, g.name)))
  $('trajectory').replaceChildren(h('p', { className: 'fine' }, 'Select an agent to see its opinion trajectory.'))
  renderCharts()
  renderAgents()
  renderWeights()
  renderTournament()
}

function renderCharts () {
  renderTimeSeries()
  renderDistribution()
  renderEffects()
}

// ---------------------------------------------------------------- tournament

function renderWeights () {
  $('method').value = state.method
  $('weights').replaceChildren(...CRITERIA.map(c => {
    const out = h('output', {}, String(state.weights[c.id]))
    return h('label', {}, h('span', {}, `${c.label} (${c.direction === 'max' ? 'more' : 'less'} is better): `, out),
      h('input', {
        type: 'range', min: 0, max: 5, step: 1, value: String(state.weights[c.id]), 'aria-label': `Weight of ${c.label}`,
        oninput: e => { state.weights[c.id] = Number(e.target.value); out.textContent = e.target.value; renderTournament() }
      }))
  }))
}

function compute () {
  const values = names().map(name => runsOf(name).map(run => CRITERIA.map(c => c.get(run))))
  const weights = CRITERIA.map(c => state.weights[c.id])
  const directions = CRITERIA.map(c => c.direction)
  const options = { seed: result.design.baseSeed }
  return {
    weights,
    weighted: tournament(values, weights, directions, { ...options, method: 'weighted' }),
    topsis: tournament(values, weights, directions, { ...options, method: 'topsis' }),
    flips: weightSensitivity(values, weights, directions, CRITERIA.map(c => c.label), state.method)
  }
}

function counterarguments (main, other, weights, flips, order) {
  const list = []
  const top = order[0]
  const n = names()
  const reps = result.design.replications
  if (reps < 3) list.push(`Only ${reps} replicate(s): rank stability and intervals say very little. Use at least 5.`)
  if (n.length < 2) return [...list, 'There is only one strategy, so there is nothing to compare.']
  if (main.pFirst[top] < 0.8) list.push(`“${n[top]}” ranks first in only ${(main.pFirst[top] * 100).toFixed(0)}% of bootstrap resamples (estimate).`)
  if (other.rank[top] !== 1) list.push(`The other method (${other.method === 'topsis' ? 'TOPSIS' : 'weighted sum'}) does not put “${n[top]}” first.`)
  const effect = effects()[top - 1]
  if (effect?.ci && effect.ci[0] <= 0 && effect.ci[1] >= 0) list.push(`Its difference in mean opinion from the baseline (${signed(effect.diff)}) has a 95% interval that includes zero (estimate).`)
  if (top === 0) list.push('The baseline wins: with these weights, none of the interventions is worth its trade-offs.')
  CRITERIA.forEach((c, k) => {
    const column = main.matrix.map(r => r[k])
    const best = c.direction === 'max' ? Math.max(...column) : Math.min(...column)
    if (Math.abs(column[top] - best) > 1e-9) list.push(`It is not the best on ${c.label.toLowerCase()}: “${n[column.indexOf(best)]}” does better (${num(best, digits(c))} against ${num(column[top], digits(c))}).`)
  })
  for (const f of flips.slice(0, 4)) list.push(`If “${f.criterion}” is ${f.change}, the winner becomes “${n[f.winner]}”.`)
  list.push('Scores are relative to the strategies compared: a small absolute gap can look large. Read the trade-off table.')
  list.push('The influence model is not calibrated on real people, and replicates vary only run randomness, not model or population uncertainty.')
  return list
}

function renderTournament () {
  let data
  try {
    data = compute()
    $('tournament-error').textContent = ''
    $('tournament-output').hidden = false
  } catch (error) {
    $('tournament-error').textContent = `Set at least one weight above 0 (${error.message}).`
    $('tournament-output').hidden = true
    return
  }
  const main = data[state.method]
  const other = data[state.method === 'weighted' ? 'topsis' : 'weighted']
  const n = names()
  const order = n.map((_, i) => i).sort((a, b) => main.rank[a] - main.rank[b] || main.meanRank[a] - main.meanRank[b])
  const tied = order.filter(i => main.rank[i] === 1)
  $('verdict').textContent = tied.length > 1
    ? `Tie between ${tied.map(i => `“${n[i]}”`).join(' and ')} (estimate).`
    : `“${n[order[0]]}” ranks first for these weights; it stays first in ${(main.pFirst[order[0]] * 100).toFixed(0)}% of ${main.samples} bootstrap resamples (estimate).`
  table('ranking', ['Strategy', 'Rank (estimate)', 'Score (estimate)', 'Weighted / TOPSIS rank', 'Rank stability: chance of 1st (estimate)', 'Mean rank (estimate)'],
    order.map(i => {
      const meter = h('span', { className: 'meter', 'aria-hidden': 'true' }, h('i', {}))
      meter.firstChild.style.width = `${main.pFirst[i] * 100}%`
      return row(n[i], [String(main.rank[i]), num(main.scores[i]), `${data.weighted.rank[i]} / ${data.topsis.rank[i]}`,
        h('td', {}, meter, `${(main.pFirst[i] * 100).toFixed(0)}%`), num(main.meanRank[i], 2)])
    }))
  table('tradeoffs', ['Objective', 'Kind', ...n],
    CRITERIA.map((c, k) => {
      const column = main.matrix.map(r => r[k])
      const best = c.direction === 'max' ? Math.max(...column) : Math.min(...column)
      return row(`${c.label} (${c.direction === 'max' ? 'higher' : 'lower'} is better)`,
        [c.kind, ...column.map(v => h('td', { className: n.length > 1 && Math.abs(v - best) <= 1e-9 ? 'best' : '' }, num(v, digits(c))))])
    }))
  $('counter').replaceChildren(...counterarguments(main, other, data.weights, data.flips, order).map(t => h('li', {}, t)))
}

// ---------------------------------------------------------------- export

function download (name, type, text) {
  const link = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name })
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

function exportJson () {
  const data = compute()
  const { design, snapshot } = result
  download('socimorrow-demo.json', 'application/json', JSON.stringify({
    disclaimer: DISCLAIMER,
    engine: 'browser demo port (rule-based)',
    experiment: { template: snapshot.template, question: snapshot.question, objective: snapshot.objective },
    design,
    runs: result.runs.map(({ scenario, replicate, seed, series, summary, applied }) => ({ scenario, replicate, seed, series, summary, applied })),
    effects_vs_baseline: { kind: 'estimate', values: effects() },
    tournament: {
      kind: 'estimate',
      weights: state.weights,
      criteria: CRITERIA.map(({ id, label, direction, kind }) => ({ id, label, direction, kind })),
      weighted_sum: data.weighted,
      topsis: data.topsis
    }
  }, null, 1))
}

// Text cells that a spreadsheet would read as a formula are prefixed with '.
const csvCell = v => (typeof v === 'string' ? `"${(/^[=+\-@\t\r]/.test(v) ? "'" + v : v).replaceAll('"', '""')}"` : v ?? '')

function exportCsv () {
  const keys = ['mean_opinion', 'median_opinion', 'variance', 'share_support', 'share_oppose', 'share_neutral', 'consensus', 'posts', 'replies', 'endorsements', 'reach', 'active_agents']
  const lines = [['kind', 'strategy', 'replicate', 'seed', 'tick', ...keys]]
  for (const run of result.runs) for (const r of run.series) lines.push(['observed', run.scenario, run.replicate + 1, run.seed, r.tick + 1, ...keys.map(k => r[k])])
  download('socimorrow-demo.csv', 'text/csv', `# ${DISCLAIMER}\r\n` + lines.map(l => l.map(csvCell).join(',')).join('\r\n'))
}

// ---------------------------------------------------------------- wiring

$('templates').append(...Object.entries(TEMPLATES).map(([key, t]) => h('button', { type: 'button', 'data-key': key, onclick: () => load(key) }, t.label)))
for (const id of ['question', 'objective', 'topic', 'network']) $(id).addEventListener('change', e => { state[id] = e.target.value; changed(); if (id === 'network') renderPreview() })
for (const [id, min, max] of [['size', LIMITS.minAgents, LIMITS.maxAgents], ['seed', 0, 1000000], ['ticks', 6, LIMITS.maxTicks], ['replicates', 1, LIMITS.maxReplicates]]) {
  $(id).addEventListener('change', e => {
    state[id] = Math.round(clamp(e.target.valueAsNumber, min, max, state[id]))
    e.target.value = state[id]
    changed()
    if (id === 'size' || id === 'seed') renderPreview()
  })
}
$('add-group').addEventListener('click', () => {
  let i = state.groups.length + 1
  while (state.groups.some(g => g.name === `Group ${i}`)) i++
  state.groups.push({ name: `Group ${i}`, share: 0.2, mean: 0, std: 0.3 })
  changed(); renderGroups(); renderStrategies(); renderPreview()
})
$('add-strategy').addEventListener('click', () => {
  let i = state.strategies.length
  while (state.strategies.some(s => s.name === `Alternative ${i}`)) i++
  state.strategies.push({ name: `Alternative ${i}`, type: 'campaign', group: '', reach: 50, strength: 0.5, tick: 6, messages: 3 })
  changed(); renderStrategies()
})
$('preview-more').addEventListener('click', () => { previewRows += 40; renderPreview() })
$('agents-more').addEventListener('click', () => { agentRows += 50; renderAgents() })
$('start').addEventListener('click', startRun)
$('cancel').addEventListener('click', () => { cancelRun(); $('progress').value = 0; $('status').textContent = 'Cancelled' })
$('inspect-strategy').addEventListener('change', renderAgents)
$('inspect-group').addEventListener('change', () => { agentRows = 25; renderAgents() })
$('method').addEventListener('change', e => { state.method = e.target.value; renderTournament() })
$('export-json').addEventListener('click', exportJson)
$('export-csv').addEventListener('click', exportCsv)

let lastWidth = window.innerWidth, resizeTimer
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => {
    if (window.innerWidth === lastWidth) return
    lastWidth = window.innerWidth
    renderPreview()
    if (result) { renderCharts(); renderTrajectory() }
  }, 150)
})

load('pricing')
