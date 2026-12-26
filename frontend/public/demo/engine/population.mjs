// Port of backend/app/engine/population.py (no demographics, custom policies or memory).
import { PCG32, fsum } from './rng.mjs'
import { buildNetwork } from './network.mjs'
import { LIMITS } from './config.mjs'

export const TRAITS = ['openness', 'conformity', 'activity', 'influence', 'stubbornness']

export const DEFAULT_DISTRIBUTIONS = {
  openness: { type: 'normal', mean: 0.5, std: 0.15 },
  conformity: { type: 'normal', mean: 0.5, std: 0.15 },
  activity: { type: 'beta', a: 2, b: 4 },
  influence: { type: 'beta', a: 2, b: 5 },
  stubbornness: { type: 'normal', mean: 0.3, std: 0.15 },
  opinion: { type: 'normal', mean: 0, std: 0.4 },
  confidence: { type: 'normal', mean: 0.5, std: 0.15 }
}

export function sample (dist, rng, low, high) {
  let value
  if (dist.type === 'normal') value = rng.gauss(dist.mean ?? (low + high) / 2, dist.std ?? (high - low) / 6)
  else if (dist.type === 'uniform') value = rng.uniform(dist.low ?? low, dist.high ?? high)
  else if (dist.type === 'beta') {
    const a = dist.low ?? low, b = dist.high ?? high
    value = a + (b - a) * rng.beta(dist.a ?? 2, dist.b ?? 2)
  } else if (dist.type === 'fixed') value = dist.value
  else throw new Error(`unknown distribution type: ${dist.type}`)
  return Math.min(high, Math.max(low, value))
}

// Largest-remainder apportionment of size across groups.
export function groupCounts (size, groups) {
  const total = fsum(groups.map(g => g.share ?? 1))
  if (!(total > 0)) throw new Error('group shares must sum to a positive number')
  const quotas = groups.map(g => size * (g.share ?? 1) / total)
  const counts = quotas.map(Math.trunc)
  const order = quotas.map((_, i) => i).sort((i, j) => (quotas[j] - counts[j]) - (quotas[i] - counts[i]) || i - j)
  for (const i of order.slice(0, size - counts.reduce((a, b) => a + b, 0))) counts[i] += 1
  return counts
}

export function validateSpec (spec) {
  if (!Number.isInteger(spec.size) || spec.size < 1 || spec.size > LIMITS.maxAgents) throw new Error(`population size must be 1 to ${LIMITS.maxAgents}`)
  const groups = spec.groups?.length ? spec.groups : [{ name: 'population', share: 1 }]
  if (groups.some(g => !g.name || !Number.isFinite(g.share ?? 1) || (g.share ?? 1) < 0)) throw new Error('every group needs a name and a non-negative share')
  if (new Set(groups.map(g => g.name)).size !== groups.length) throw new Error('group names must be unique')
  return groups
}

export function buildPopulation (spec, seed) {
  const groups = validateSpec(spec)
  const root = new PCG32(seed).fork('population')
  const rng = root.fork('agents')
  const agents = [], blocks = []
  const width = Math.max(4, String(spec.size).length)
  groupCounts(spec.size, groups).forEach((count, g) => {
    const group = groups[g]
    for (let c = 0; c < count; c++) {
      const number = agents.length + 1
      const traits = {}
      for (const t of TRAITS) traits[t] = sample(group.traits?.[t] ?? DEFAULT_DISTRIBUTIONS[t], rng, 0, 1)
      const opinion = sample(group.opinion ?? DEFAULT_DISTRIBUTIONS.opinion, rng, -1, 1)
      const confidence = sample(group.confidence ?? DEFAULT_DISTRIBUTIONS.confidence, rng, 0, 1)
      agents.push({ id: `a${String(number).padStart(width, '0')}`, group: group.name, traits, opinion, confidence })
      blocks.push(g)
    }
  })
  return { seed, spec, agents, network: buildNetwork(spec.network, blocks, root.fork('network')) }
}
