// Port of backend/app/engine/network.py. following[i] = agents that i follows (sorted).
function position (row, value) {
  let lo = 0, hi = row.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (row[mid] < value) lo = mid + 1
    else hi = mid
  }
  return lo
}

export class Network {
  constructor (n) {
    this.n = n
    this.following = Array.from({ length: n }, () => [])
    this.followers = Array.from({ length: n }, () => [])
  }

  follows (a, b) {
    const row = this.following[a]
    return row[position(row, b)] === b
  }

  addEdge (a, b) {
    if (a === b || this.follows(a, b)) return false
    this.following[a].splice(position(this.following[a], b), 0, b)
    this.followers[b].splice(position(this.followers[b], a), 0, a)
    return true
  }

  removeEdge (a, b) {
    if (!this.follows(a, b)) return false
    this.following[a].splice(position(this.following[a], b), 1)
    this.followers[b].splice(position(this.followers[b], a), 1)
    return true
  }

  get edgeCount () { return this.following.reduce((s, row) => s + row.length, 0) }

  clone () {
    const net = new Network(0)
    net.n = this.n
    net.following = this.following.map(r => r.slice())
    net.followers = this.followers.map(r => r.slice())
    return net
  }
}

function * skipSample (total, p, rng) {
  if (p <= 0 || total <= 0) return
  if (p >= 1) {
    for (let i = 0; i < total; i++) yield i
    return
  }
  const logQ = Math.log1p(-p)
  let i = -1
  for (;;) {
    i += 1 + Math.trunc(Math.log(1 - rng.random()) / logQ)
    if (i >= total) return
    yield i
  }
}

export function erdosRenyi (n, p, rng) {
  const net = new Network(n)
  for (const index of skipSample(n * (n - 1), p, rng)) {
    const i = Math.floor(index / (n - 1)), j = index % (n - 1)
    net.addEdge(i, j < i ? j : j + 1)
  }
  return net
}

export function wattsStrogatz (n, k, beta, rng) {
  const net = new Network(n)
  const half = Math.min(Math.max(Math.floor(k / 2), 0), Math.floor((n - 1) / 2))
  const mod = x => ((x % n) + n) % n
  for (let i = 0; i < n; i++) {
    for (let d = 1; d <= half; d++) {
      net.addEdge(i, mod(i + d))
      net.addEdge(i, mod(i - d))
    }
  }
  for (let i = 0; i < n; i++) {
    for (let d = 1; d <= half; d++) {
      for (const target of [mod(i + d), mod(i - d)]) {
        if (rng.random() < beta && net.follows(i, target) && net.following[i].length < n - 1) {
          let next = rng.bounded(n)
          while (next === i || net.follows(i, next)) next = rng.bounded(n)
          net.removeEdge(i, target)
          net.addEdge(i, next)
        }
      }
    }
  }
  return net
}

export function barabasiAlbert (n, m, rng, reciprocity = 0.3) {
  const net = new Network(n)
  if (n < 2) return net
  m = Math.max(1, Math.min(m, n - 1))
  const urn = []
  const link = (a, b) => { if (net.addEdge(a, b)) urn.push(a, b) }
  const seedSize = m + 1
  for (let i = 0; i < seedSize; i++) for (let j = 0; j < seedSize; j++) link(i, j)
  for (let node = seedSize; node < n; node++) {
    const targets = []
    while (targets.length < m) {
      const candidate = rng.choice(urn)
      if (!targets.includes(candidate)) targets.push(candidate)
    }
    for (const target of targets) {
      link(node, target)
      if (rng.random() < reciprocity) link(target, node)
    }
  }
  return net
}

export function stochasticBlock (blocks, pIn, pOut, rng) {
  const net = new Network(blocks.length)
  const members = new Map()
  blocks.forEach((label, i) => {
    if (!members.has(label)) members.set(label, [])
    members.get(label).push(i)
  })
  const labels = [...members.keys()].sort((a, b) => a - b)
  for (const a of labels) {
    for (const b of labels) {
      const rows = members.get(a), cols = members.get(b)
      for (const index of skipSample(rows.length * cols.length, a === b ? pIn : pOut, rng)) {
        net.addEdge(rows[Math.floor(index / cols.length)], cols[index % cols.length])
      }
    }
  }
  return net
}

export const NETWORK_TYPES = ['small_world', 'random', 'scale_free', 'groups']

export function buildNetwork (spec, blocks, rng) {
  const { type = 'small_world', ...p } = spec ?? {}
  const n = blocks.length
  if (type === 'random') return erdosRenyi(n, p.p ?? Math.min(1, (p.avg_degree ?? 8) / Math.max(n - 1, 1)), rng)
  if (type === 'small_world') return wattsStrogatz(n, p.k ?? 8, p.beta ?? 0.1, rng)
  if (type === 'scale_free') return barabasiAlbert(n, p.m ?? 4, rng, p.reciprocity ?? 0.3)
  if (type === 'groups') return stochasticBlock(blocks, p.p_in ?? Math.min(1, 8 / Math.max(n, 1)), p.p_out ?? Math.min(1, 1 / Math.max(n, 1)), rng)
  throw new Error(`unknown network type: ${type}`)
}
