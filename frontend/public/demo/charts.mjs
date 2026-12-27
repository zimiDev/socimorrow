// Small dependency-free SVG charts. Every chart has an aria-label; app.mjs adds text summaries and tables.
const NS = 'http://www.w3.org/2000/svg'
export const SERIES = [
  { color: '#a1a1aa', dash: '6 4' }, // baseline: neutral, dashed
  { color: '#FF4500', dash: '' },
  { color: '#3987e5', dash: '2 3' },
  { color: '#199e70', dash: '10 3 2 3' }
]

function el (parent, tag, attrs = {}, text) {
  const node = document.createElementNS(NS, tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v)
  if (text !== undefined) node.textContent = text
  parent?.appendChild(node)
  return node
}

function frame (container, label, height) {
  container.replaceChildren()
  const width = Math.max(240, container.clientWidth || 600)
  const svg = el(null, 'svg', { viewBox: `0 0 ${width} ${height}`, width: '100%', height, role: 'img', 'aria-label': label })
  container.appendChild(svg)
  return { svg, width }
}

const scale = (d0, d1, r0, r1) => v => r0 + (v - d0) / (d1 - d0 || 1) * (r1 - r0)
const fmt = v => (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2))

function yAxis (svg, ticks, y, left, right, format = fmt) {
  for (const t of ticks) {
    el(svg, 'line', { x1: left, x2: right, y1: y(t), y2: y(t), class: t === 0 ? 'axis' : 'grid' })
    el(svg, 'text', { x: left - 6, y: y(t) + 4, 'text-anchor': 'end' }, format(t))
  }
}

export const niceRange = (values, pad = 0.05, floor = -Infinity, ceil = Infinity) => {
  const lo = Math.min(...values), hi = Math.max(...values)
  const step = Math.max((hi - lo) * 0.15, pad)
  return [Math.max(floor, lo - step), Math.min(ceil, hi + step)]
}

// series: [{name, values, low?, high?, style}]
export function lineChart (container, series, { label, domain, xLabel = 'tick', height = 240 }) {
  const { svg, width } = frame(container, label, height)
  const left = 42, right = width - 10, top = 8, bottom = height - 28
  const n = series[0].values.length
  const x = scale(0, Math.max(1, n - 1), left, right)
  const y = scale(domain[0], domain[1], bottom, top)
  yAxis(svg, [0, 1, 2, 3, 4].map(i => domain[0] + i * (domain[1] - domain[0]) / 4), y, left, right)
  for (const t of [0, Math.round((n - 1) / 2), n - 1]) {
    el(svg, 'text', { x: x(t), y: height - 10, 'text-anchor': t === 0 ? 'start' : t === n - 1 ? 'end' : 'middle' }, `${xLabel} ${t + 1}`)
  }
  for (const s of series) {
    if (s.low) {
      const path = [...s.high.map((v, i) => `${x(i)},${y(v)}`), ...s.low.map((v, i) => `${x(i)},${y(v)}`).reverse()]
      el(svg, 'polygon', { points: path.join(' '), fill: s.style.color, opacity: 0.16 })
    }
  }
  for (const s of series) {
    el(svg, 'polyline', { points: s.values.map((v, i) => `${x(i)},${y(v)}`).join(' '), fill: 'none', stroke: s.style.color, 'stroke-width': 2, 'stroke-dasharray': s.style.dash, 'stroke-linejoin': 'round' })
  }
  const cross = el(svg, 'line', { y1: top, y2: bottom, class: 'cross', visibility: 'hidden' })
  const tip = document.createElement('div')
  tip.className = 'tip'
  tip.hidden = true
  container.appendChild(tip)
  svg.addEventListener('pointermove', event => {
    const box = svg.getBoundingClientRect()
    const px = (event.clientX - box.left) * width / box.width
    const i = Math.max(0, Math.min(n - 1, Math.round((px - left) / (right - left) * (n - 1))))
    cross.setAttribute('x1', x(i))
    cross.setAttribute('x2', x(i))
    cross.setAttribute('visibility', 'visible')
    tip.replaceChildren(...[`${xLabel} ${i + 1}`, ...series.map(s => `${s.name}: ${s.values[i].toFixed(3)}`)].map(t => Object.assign(document.createElement('div'), { textContent: t })))
    tip.hidden = false
    tip.style.left = `${Math.min(Math.max(0, x(i) / width * box.width + 10), box.width - tip.offsetWidth)}px`
  })
  svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden') })
}

// counts per bin over opinion range -1..1
export function histogramChart (container, counts, { label, color = '#FF4500', height = 150, max }) {
  const { svg, width } = frame(container, label, height)
  const left = 34, right = width - 4, top = 8, bottom = height - 24
  const peak = max ?? Math.max(1, ...counts)
  const y = scale(0, peak, bottom, top)
  yAxis(svg, [0, peak / 2, peak], y, left, right, v => String(Math.round(v)))
  const w = (right - left) / counts.length
  counts.forEach((c, i) => {
    const h = bottom - y(c)
    if (h <= 0) return
    const x = left + i * w + 1, r = Math.min(4, h, (w - 2) / 2)
    const rect = el(svg, 'path', { d: `M${x},${bottom}v${-(h - r)}q0,${-r} ${r},${-r}h${w - 2 - 2 * r}q${r},0 ${r},${r}v${h - r}z`, fill: color })
    el(rect, 'title', {}, `${(-1 + i * 0.2).toFixed(1)} to ${(-0.8 + i * 0.2).toFixed(1)}: ${Number(c.toFixed(1))} agents`)
  })
  for (const [v, anchor] of [[-1, 'start'], [0, 'middle'], [1, 'end']]) {
    el(svg, 'text', { x: left + (v + 1) / 2 * (right - left), y: height - 7, 'text-anchor': anchor }, v === -1 ? '-1 against' : v === 1 ? '+1 for' : '0')
  }
}

// rows: [{name, value, ci: [lo, hi] | null, style}]
export function intervalChart (container, rows, { label }) {
  const height = rows.length * 46 + 28
  const { svg, width } = frame(container, label, height)
  const all = rows.flatMap(r => [r.value, ...(r.ci ?? [])])
  const reach = Math.max(0.02, ...all.map(Math.abs)) * 1.15
  const x = scale(-reach, reach, 12, width - 12)
  el(svg, 'line', { x1: x(0), x2: x(0), y1: 0, y2: height - 22, class: 'axis' })
  rows.forEach((row, i) => {
    const y = i * 46 + 32
    el(svg, 'text', { x: 4, y: y - 16, class: 'name' }, `${row.name}: ${row.value >= 0 ? '+' : ''}${row.value.toFixed(3)}`)
    if (row.ci) el(svg, 'line', { x1: x(row.ci[0]), x2: x(row.ci[1]), y1: y, y2: y, stroke: row.style.color, 'stroke-width': 2 })
    el(svg, 'circle', { cx: x(row.value), cy: y, r: 6, fill: row.style.color, stroke: '#16161A', 'stroke-width': 2 })
  })
  for (const [v, anchor] of [[-reach, 'start'], [0, 'middle'], [reach, 'end']]) el(svg, 'text', { x: x(v), y: height - 6, 'text-anchor': anchor }, v === 0 ? '0' : v.toFixed(2))
}
