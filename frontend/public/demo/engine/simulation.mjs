// Port of the tick loop in backend/app/engine/simulation.py: synchronous, rule policy only.
// No events log, checkpoints, pause, governor, memory or LLM policies.
import { PCG32 } from './rng.mjs'
import { makeConfig, LIMITS } from './config.mjs'
import { decide } from './behavior.mjs'
import * as interaction from './interaction.mjs'
import { applyIntervention, validateIntervention } from './interventions.mjs'
import { opinionMetrics, mean } from './metrics.mjs'

// Assumed strength of an intervention, used only by the tournament's effort criterion.
function magnitude (spec) {
  if (spec.type === 'set_activity') return 'multiplier' in spec ? Math.abs(spec.multiplier - 1) : spec.value
  if (spec.type === 'shift_opinion') return Math.abs('delta' in spec ? spec.delta : spec.amount ?? 0.5)
  return Math.abs(spec.stance)
}

export function newWorld (population) {
  return {
    agents: population.agents.map(a => ({ ...a, traits: { ...a.traits } })),
    network: population.network.clone(),
    posts: [],
    inbox: population.agents.map(() => new Map()),
    exposures: population.agents.map(() => new Map()),
    boosts: [],
    deliveries: 0
  }
}

export function diurnal (config, tick) {
  const hour = (config.clock.startHour + tick * config.clock.tickHours) % 24
  const { diurnalAmplitude: a, peakHour } = config.activation
  return 1 + a * Math.cos(2 * Math.PI * (hour - peakHour) / 24)
}

// options: {seed, interventions, record, onTick}. record keeps per-agent trajectories.
export function simulate (population, overrides = {}, { seed = 0, interventions = [], record = false, onTick } = {}) {
  const config = makeConfig(overrides)
  if (!Number.isInteger(config.ticks) || config.ticks < LIMITS.minTicks || config.ticks > LIMITS.maxTicks) {
    throw new Error(`ticks must be ${LIMITS.minTicks} to ${LIMITS.maxTicks}`)
  }
  const world = newWorld(population)
  const scheduled = interventions.map((spec, seq) => ({ seq, spec: validateIntervention(spec) }))
    .sort((a, b) => a.spec.tick - b.spec.tick || a.seq - b.seq)
  const root = new PCG32(seed)
  const activation = root.fork('activation')
  const decideStream = root.fork('decide')
  const interventionStream = root.fork('intervention')
  const stats = world.agents.map(() => ({ activations: 0, posts: 0, replies: 0, endorsements: 0, seen: 0 }))
  const trajectories = record ? world.agents.map(a => [a.opinion]) : null
  const lastPost = record ? world.agents.map(() => null) : null
  const series = []
  const applied = []
  let next = 0, depth = 0

  for (let tick = 0; tick < config.ticks; tick++) {
    const deliveriesBefore = world.deliveries
    const before = world.agents.map(a => a.opinion)

    // 1. interventions
    world.boosts = world.boosts.filter(b => b.until > tick)
    while (next < scheduled.length && scheduled[next].spec.tick <= tick) {
      const { seq, spec } = scheduled[next++]
      applied.push({ tick, magnitude: magnitude(spec), ...applyIntervention(world, spec, tick, interventionStream.fork(seq)) })
    }

    // 2. activation
    const order = world.agents.map((_, i) => i)
    activation.shuffle(order)
    const d = diurnal(config, tick)
    const active = order.filter(i => activation.random() < world.agents[i].traits.activity * d)

    // 3. feed, influence and decision (every agent reads the state at the start of the tick)
    const decideRoot = decideStream.fork(tick)
    const jobs = active.map(i => {
      const agent = world.agents[i]
      const feed = interaction.buildFeed(world, i, tick, config.feed)
      const opinion = interaction.updateOpinion(agent.opinion, agent.traits.openness, agent.traits.stubbornness, feed, config.influence)
      const decision = decide({
        traits: agent.traits, opinion, confidence: agent.confidence, feed, topic: config.topic,
        epsilon: interaction.epsilon(agent.traits.openness, config.influence)
      }, config.behavior, decideRoot.fork(i))
      return { i, feed, opinion, decision }
    })

    // 4. apply in activation order
    let posts = 0, replies = 0, endorsements = 0
    for (const { i, feed, opinion, decision } of jobs) {
      const agent = world.agents[i]
      stats[i].activations += 1
      for (const item of feed) {
        world.inbox[i].delete(item.postId)
        world.exposures[i].set(item.postId, item.hop)
      }
      stats[i].seen += feed.length
      agent.opinion = opinion
      const { action, target } = decision
      if (action === 'endorse') {
        const post = world.posts[target]
        interaction.endorse(world, i, post)
        stats[i].endorsements += 1
        endorsements += 1
      } else if (action === 'post' || action === 'reply') {
        const post = {
          id: world.posts.length, tick, author: i, stance: decision.stance, text: decision.text,
          parent: action === 'reply' ? target : null, reach: 0, endorsements: 0, depth: 0,
          influence: agent.traits.influence, tie: null
        }
        world.posts.push(post)
        interaction.publish(world, post)
        if (action === 'post') { posts += 1; stats[i].posts += 1 } else { replies += 1; stats[i].replies += 1 }
        if (record) lastPost[i] = { tick, stance: post.stance, text: post.text }
      }
    }

    for (const p of world.posts) if (p.depth > depth) depth = p.depth
    const opinions = world.agents.map(a => a.opinion)
    series.push({
      tick,
      ...opinionMetrics(opinions, config.metrics.consensusBand, config.metrics.supportThreshold),
      posts, replies, endorsements,
      reach: world.deliveries - deliveriesBefore,
      active_agents: active.length,
      opinion_change: mean(opinions.map((o, i) => Math.abs(o - before[i]))),
      diffusion_depth: depth
    })
    if (record) opinions.forEach((o, i) => trajectories[i].push(o))
    onTick?.(tick + 1, config.ticks)
  }

  const total = key => series.reduce((s, row) => s + row[key], 0)
  return {
    series,
    summary: {
      final: series.at(-1),
      totals: { posts: total('posts'), replies: total('replies'), endorsements: total('endorsements'), reach: total('reach') },
      time_to_consensus: series.find(r => r.consensus >= config.metrics.consensusShare)?.tick ?? null
    },
    applied,
    ...(record ? { trajectories, stats, lastPost } : {})
  }
}
