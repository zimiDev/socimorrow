// Decision Tournament: multi-criteria ranking (weighted sum and TOPSIS) with bootstrap rank stability.
import { PCG32, fsum } from './rng.mjs'

// kind: observed = averaged straight from simulation counts; estimate = a summary that involves a judgement call.
export const CRITERIA = [
  { id: 'mean_opinion', label: 'Mean opinion', direction: 'max', kind: 'observed', get: run => run.summary.final.mean_opinion },
  { id: 'share_support', label: 'Share supporting', direction: 'max', kind: 'estimate', get: run => run.summary.final.share_support },
  { id: 'share_oppose', label: 'Share opposing', direction: 'min', kind: 'estimate', get: run => run.summary.final.share_oppose },
  { id: 'variance', label: 'Polarization (opinion variance)', direction: 'min', kind: 'observed', get: run => run.summary.final.variance },
  { id: 'engagement', label: 'Engagement (posts and replies)', direction: 'max', kind: 'observed', get: run => run.summary.totals.posts + run.summary.totals.replies },
  { id: 'effort', label: 'Intervention effort', direction: 'min', kind: 'estimate', get: run => effort(run) }
]

// Assumed cost proxy: agents targeted x assumed strength of each intervention. Not a measured cost.
export function effort (run) {
  return fsum(run.applied.map(a => a.targets * (a.magnitude ?? 1)))
}

function normaliseWeights (weights) {
  const total = fsum(weights)
  if (!(total > 0) || weights.some(w => !(w >= 0))) throw new Error('weights must be non-negative with a positive sum')
  return weights.map(w => w / total)
}

// matrix[strategy][criterion]; min-max per criterion, direction-adjusted. A constant column scores 1 for all.
export function weightedSum (matrix, weights, directions) {
  const w = normaliseWeights(weights)
  const columns = directions.map((dir, c) => {
    const col = matrix.map(row => row[c])
    const min = Math.min(...col), max = Math.max(...col)
    return col.map(v => max - min <= 1e-12 ? 1 : dir === 'max' ? (v - min) / (max - min) : (max - v) / (max - min))
  })
  return matrix.map((_, s) => fsum(w.map((weight, c) => weight * columns[c][s])))
}

export function topsis (matrix, weights, directions) {
  const w = normaliseWeights(weights)
  const columns = directions.map((_, c) => {
    const col = matrix.map(row => row[c])
    const norm = Math.sqrt(fsum(col.map(v => v * v)))
    return col.map(v => norm > 0 ? w[c] * v / norm : 0)
  })
  const ideal = columns.map((col, c) => directions[c] === 'max' ? Math.max(...col) : Math.min(...col))
  const worst = columns.map((col, c) => directions[c] === 'max' ? Math.min(...col) : Math.max(...col))
  return matrix.map((_, s) => {
    const dist = ref => Math.sqrt(fsum(columns.map((col, c) => (col[s] - ref[c]) ** 2)))
    const up = dist(ideal), down = dist(worst)
    return up + down > 0 ? down / (up + down) : 0.5
  })
}

// 1 = best. Ties (within 1e-9) share the better rank.
export function ranks (scores) {
  return scores.map(s => 1 + scores.filter(o => o > s + 1e-9).length)
}

const METHODS = { weighted: weightedSum, topsis }
const average = rows => rows[0].map((_, c) => fsum(rows.map(r => r[c])) / rows.length)

// values[strategy][replicate][criterion]. Replicate indices are resampled jointly (paired seeds).
export function tournament (values, weights, directions, { method = 'weighted', samples = 1000, seed = 1 } = {}) {
  const score = METHODS[method]
  const matrix = values.map(average)
  const scores = score(matrix, weights, directions)
  const rank = ranks(scores)
  const n = values[0].length
  const first = values.map(() => 0)
  const rankSum = values.map(() => 0)
  const rng = new PCG32(seed).fork('bootstrap')
  for (let b = 0; b < samples; b++) {
    const pick = Array.from({ length: n }, () => rng.bounded(n))
    const r = ranks(score(values.map(reps => average(pick.map(i => reps[i]))), weights, directions))
    const winners = r.filter(x => x === 1).length
    r.forEach((x, s) => {
      rankSum[s] += x
      if (x === 1) first[s] += 1 / winners
    })
  }
  return { method, matrix, scores, rank, pFirst: first.map(f => f / samples), meanRank: rankSum.map(s => s / samples), samples }
}

// Which single-weight changes (drop to 0, or double) change the winner?
export function weightSensitivity (values, weights, directions, labels, method = 'weighted') {
  const matrix = values.map(average)
  const winner = w => { const s = METHODS[method](matrix, w, directions); return s.indexOf(Math.max(...s)) }
  const base = winner(weights)
  const flips = []
  weights.forEach((weight, c) => {
    if (!weight) return
    for (const [change, factor] of [['ignored', 0], ['doubled', 2]]) {
      const w = weights.map((x, i) => (i === c ? x * factor : x))
      if (fsum(w) <= 0) continue
      const to = winner(w)
      if (to !== base) flips.push({ criterion: labels[c], change, winner: to })
    }
  })
  return flips
}
