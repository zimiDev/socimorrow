// Port of the per-tick metrics in backend/app/engine/metrics.py (no behaviour clusters).
import { fsum } from './rng.mjs'

export function histogram (values, bins = 10, low = -1, high = 1) {
  const counts = new Array(bins).fill(0)
  const edge = i => low + i * ((high - low) / bins)
  for (const x of values) {
    let i = Math.min(bins - 1, Math.max(0, Math.floor((x - low) / (high - low) * bins)))
    if (i > 0 && x < edge(i)) i -= 1
    else if (i < bins - 1 && x >= edge(i + 1)) i += 1
    counts[i] += 1
  }
  return counts
}

export const mean = values => fsum(values) / values.length

export function median (values) {
  const s = [...values].sort((a, b) => a - b)
  const mid = s.length >> 1
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2
}

export function bimodality (values) {
  const n = values.length
  if (n < 4) return null
  const m = mean(values)
  const moment = k => mean(values.map(v => (v - m) ** k))
  const m2 = moment(2)
  if (m2 <= 1e-18) return null
  const skew = moment(3) / m2 ** 1.5 * (n * (n - 1)) ** 0.5 / (n - 2)
  const g2 = moment(4) / m2 ** 2 - 3
  const kurtosis = ((n + 1) * g2 + 6) * (n - 1) / ((n - 2) * (n - 3))
  return (skew ** 2 + 1) / (kurtosis + 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)))
}

export function opinionMetrics (opinions, band = 0.1, threshold = 0.2) {
  const n = opinions.length
  const m = mean(opinions)
  const med = median(opinions)
  const share = test => opinions.filter(test).length / n
  return {
    mean_opinion: m,
    median_opinion: med,
    opinion_histogram: histogram(opinions),
    share_support: share(x => x > threshold),
    share_oppose: share(x => x < -threshold),
    share_neutral: share(x => Math.abs(x) <= threshold),
    variance: mean(opinions.map(x => (x - m) ** 2)),
    bimodality_coefficient: bimodality(opinions),
    consensus: share(x => Math.abs(x - med) <= band)
  }
}
