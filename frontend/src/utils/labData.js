// Pure transforms from Decision Lab API payloads to chart and table data.

// Dark-surface categorical order (validated: lightness, chroma, CVD, contrast);
// dashes are the secondary encoding. The baseline is always neutral and dashed.
export const BASELINE_STYLE = { color: '#A1A1AA', dash: '6 4' }
export const SERIES_STYLES = [
  { color: '#FF4500', dash: '' },
  { color: '#3987E5', dash: '2 3' },
  { color: '#199E70', dash: '10 3' },
  { color: '#C98500', dash: '10 3 2 3' },
  { color: '#9085E9', dash: '5 2' },
  { color: '#D55181', dash: '1 3' }
]
const OTHER_STYLE = { color: '#6B6B76', dash: '3 3' }

// Colour follows the scenario (its position in the server's stable order)
export const scenarioStyles = (scenarios) => {
  const styles = {}
  let next = 0
  for (const s of scenarios) {
    const id = s.scenario_id ?? s.id
    styles[id] = s.baseline ? BASELINE_STYLE : SERIES_STYLES[next++] ?? OTHER_STYLE
  }
  return styles
}

export const formatNumber = (value, digits = 4) => {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—'
  return String(Number(Number(value).toPrecision(digits)))
}
export const formatCi = (ci) => ci ? `[${formatNumber(ci[0])}, ${formatNumber(ci[1])}]` : '—'
export const formatPercent = (value) =>
  value === null || value === undefined ? '—' : `${formatNumber(value * 100, 3)}%`

// Largest-Triangle-Three-Buckets: keeps the visual shape of long series
export const downsample = (points, max) => {
  if (max < 3 || points.length <= max) return points
  const out = [points[0]]
  const size = (points.length - 2) / (max - 2)
  let last = points[0]
  for (let i = 0; i < max - 2; i++) {
    const start = Math.floor(i * size) + 1
    const end = Math.floor((i + 1) * size) + 1
    const nextEnd = Math.min(Math.floor((i + 2) * size) + 1, points.length)
    const next = points.slice(end, nextEnd)
    const ax = next.reduce((a, p) => a + p.x, 0) / next.length
    const ay = next.reduce((a, p) => a + p.y, 0) / next.length
    let best = points[start]
    let area = -1
    for (let j = start; j < end; j++) {
      const a = Math.abs((last.x - ax) * (points[j].y - last.y) - (last.x - points[j].x) * (ay - last.y))
      if (a > area) { area = a; best = points[j] }
    }
    out.push(best)
    last = best
  }
  out.push(points[points.length - 1])
  return out
}

// One line with its CI band per scenario, from GET .../compare
export const dynamicsSeries = (comparison, metric, max = 200) => {
  const styles = scenarioStyles(comparison.scenarios)
  return comparison.scenarios.map((s) => ({
    id: s.scenario_id,
    name: s.name,
    ...styles[s.scenario_id],
    points: downsample((s.dynamics?.series ?? [])
      .filter((row) => row[metric]?.mean !== null && row[metric]?.mean !== undefined)
      .map((row) => ({ x: row.tick, y: row[metric].mean, lo: row[metric].ci95?.[0] ?? null, hi: row[metric].ci95?.[1] ?? null })), max)
  }))
}

// Equal-width bins; the last bin includes the upper edge
export const histogram = (values, bins = 20, low = -1, high = 1) => {
  const counts = new Array(bins).fill(0)
  for (const v of values) {
    if (v < low || v > high) continue
    counts[Math.min(bins - 1, Math.floor((v - low) / (high - low) * bins))] += 1
  }
  return counts
}
// Opinion histograms span [-1, 1]
export const binRows = (counts, low = -1, high = 1) => counts.map((value, i) => {
  const width = (high - low) / counts.length
  return { label: `${formatNumber(low + i * width, 2)} … ${formatNumber(low + (i + 1) * width, 2)}`, value }
})

export const opinionShares = ({ share_support: support, share_oppose: oppose }) => ({
  support, oppose, neutral: Math.max(0, 1 - support - oppose)
})

// Range of the replicate means around the reference mean, widest first
export const tornadoRows = (sensitivity, metric) => (sensitivity?.parameters ?? [])
  .map(({ parameter, effects }) => {
    const effect = effects[metric]
    const reference = effect?.points.find((p) => p.scenario_id === sensitivity.reference_id)
    if (!effect?.points.length || !reference) return null
    const sorted = [...effect.points].sort((a, b) => a.mean - b.mean)
    const low = sorted[0]
    const high = sorted[sorted.length - 1]
    return {
      parameter, reference: reference.mean, slope: effect.slope, range: effect.range,
      low: low.mean - reference.mean, high: high.mean - reference.mean,
      lowValue: low.value, highValue: high.value, evidence: effect.evidence
    }
  })
  .filter(Boolean)
  .sort((a, b) => b.range - a.range)

// cell[a][b]: 'better' if a dominates b, 'worse' if dominated, else 'trade_off'
export const dominanceMatrix = (tradeOffs) => {
  const cells = {}
  for (const { a, b, relation } of tradeOffs) {
    cells[a] ??= {}
    cells[b] ??= {}
    cells[a][b] = relation === 'a_dominates' ? 'better' : relation === 'b_dominates' ? 'worse' : 'trade_off'
    cells[b][a] = relation === 'b_dominates' ? 'better' : relation === 'a_dominates' ? 'worse' : 'trade_off'
  }
  return cells
}

// True when a tournament cites runs that are not part of the current results
export const isStale = (tournament, comparison) => {
  const current = new Set(comparison.scenarios.flatMap((s) => s.run_ids))
  return tournament.result.strategies.some((s) => s.run_ids.some((id) => !current.has(id)))
}

export const parseValues = (text) => {
  const parts = String(text).split(',').map((p) => p.trim()).filter(Boolean)
  const values = parts.map(Number)
  return parts.length && values.every(Number.isFinite) ? values : null
}

export const INTERVENTION_FIELDS = {
  inject_post: ['stance', 'text', 'influence', 'boost'],
  shift_opinion: ['delta', 'toward', 'amount'],
  set_activity: ['value', 'multiplier'],
  exposure_boost: ['stance', 'boost', 'tolerance', 'duration', 'extra_slots'],
  add_edges: ['followee'],
  remove_edges: ['followee']
}

// Form values (strings, possibly empty) to the strict intervention spec
export const interventionSpec = (form) => {
  const spec = { type: form.type, tick: Number(form.tick) }
  for (const field of INTERVENTION_FIELDS[form.type]) {
    const value = form[field]
    if (value === '' || value === undefined || value === null) continue
    spec[field] = field === 'text' || field === 'followee' ? String(value) : Number(value)
  }
  const target = {}
  if (form.group) target.group = form.group
  if (form.fraction !== '' && form.fraction !== undefined && form.fraction !== null) target.fraction = Number(form.fraction)
  if (Object.keys(target).length) spec.target = target
  return spec
}

export const ACTIVE_RUN = ['queued', 'running']
export const isActive = (run) => ACTIVE_RUN.includes(run.status)
export const runActions = (run) => {
  if (run.requested) return run.requested === 'pause' ? ['cancel'] : []
  if (isActive(run)) return ['pause', 'cancel']
  return run.status === 'paused' ? ['resume', 'cancel'] : []
}
