// Across-replicate statistics (lab analytics layer in the spec): t intervals and effect sizes.
import { fsum } from './rng.mjs'

// Two-sided 95% Student t quantiles for df 1..30.
const T95 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
  2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042]
export const t95 = df => (df <= 30 ? T95[df - 1] : 1.96)

export function describe (values) {
  const n = values.length
  const mean = fsum(values) / n
  if (n < 2) return { n, mean, sd: null, ci: null }
  const sd = Math.sqrt(fsum(values.map(v => (v - mean) ** 2)) / (n - 1))
  const half = t95(n - 1) * sd / Math.sqrt(n)
  return { n, mean, sd, ci: [mean - half, mean + half] }
}

// Replicates share seeds (common random numbers), so the difference CI is paired.
export function effectSize (values, baseline) {
  const diffs = values.map((v, i) => v - baseline[i])
  const paired = describe(diffs)
  const a = describe(values), b = describe(baseline)
  let g = null
  if (a.n > 1) {
    const pooled = Math.sqrt((a.sd ** 2 + b.sd ** 2) / 2)
    if (pooled > 1e-12) g = (a.mean - b.mean) / pooled * (1 - 3 / (4 * (a.n + b.n - 2) - 1))
  }
  return { diff: paired.mean, ci: paired.ci, hedges_g: g }
}
