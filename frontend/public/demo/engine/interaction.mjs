// Port of backend/app/engine/interaction.py plus WorldState.deliver from world.py.
export const CAMPAIGN_AUTHOR = -1
const INDIRECT_TIE = 0.5

export function deliver (world, post, agent, hop, boost = 0) {
  if (agent === post.author || world.exposures[agent].has(post.id) || world.inbox[agent].has(post.id)) return false
  world.inbox[agent].set(post.id, [hop, boost])
  post.reach += 1
  post.depth = Math.max(post.depth, hop)
  world.deliveries += 1
  return true
}

export const epsilon = (openness, cfg) => cfg.epsMin + (cfg.epsMax - cfg.epsMin) * openness

export function buildFeed (world, i, tick, cfg) {
  const box = world.inbox[i]
  if (!box.size) return []
  const opinion = world.agents[i].opinion
  const boosts = world.boosts.filter(b => b.until > tick && b.agents.has(i))
  const size = cfg.size + boosts.reduce((s, b) => s + b.extraSlots, 0)
  const ranked = [], expired = []
  for (const [pid, [hop, extra]] of box) {
    const post = world.posts[pid]
    const age = tick - post.tick
    if (age > cfg.window) { expired.push(pid); continue }
    let score = cfg.wRecency * 0.5 ** (age / cfg.halfLife) + cfg.wInfluence * post.influence +
      cfg.wHomophily * (1 - Math.abs(opinion - post.stance) / 2) + extra
    for (const b of boosts) if (Math.abs(post.stance - b.stance) <= b.tolerance) score += b.boost
    ranked.push({ pid, hop, score })
  }
  for (const pid of expired) box.delete(pid)
  ranked.sort((a, b) => b.score - a.score || a.pid - b.pid)
  return ranked.slice(0, size).map(({ pid, hop }) => {
    const post = world.posts[pid]
    const tie = post.tie ?? (world.network.follows(i, post.author) ? 1 : INDIRECT_TIE)
    return { postId: pid, stance: post.stance, hop, tie, influence: post.influence }
  })
}

export function updateOpinion (opinion, openness, stubbornness, feed, cfg) {
  const eps = epsilon(openness, cfg)
  const plasticity = 1 - stubbornness
  for (const item of feed) {
    const gap = item.stance - opinion
    const weight = (0.5 + 0.5 * item.influence) * item.tie
    if (Math.abs(gap) < eps) opinion += cfg.mu * plasticity * weight * gap
    else if (cfg.repulsion && Math.abs(gap) > cfg.rejectionThreshold) opinion -= cfg.muRepulsion * plasticity * weight * gap
    opinion = Math.max(-1, Math.min(1, opinion))
  }
  return opinion
}

export function publish (world, post) {
  for (const follower of world.network.followers[post.author]) deliver(world, post, follower, 0)
  if (post.parent !== null) {
    const parentAuthor = world.posts[post.parent].author
    if (parentAuthor !== CAMPAIGN_AUTHOR) deliver(world, post, parentAuthor, 0)
  }
}

export function endorse (world, endorser, post) {
  post.endorsements += 1
  const hop = (world.exposures[endorser].get(post.id) ?? 0) + 1
  for (const follower of world.network.followers[endorser]) deliver(world, post, follower, hop)
}
