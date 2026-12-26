// Port of backend/app/engine/interventions.py (shift_opinion, set_activity, inject_post, exposure_boost).
// add_edges / remove_edges are not ported.
import { CAMPAIGN_AUTHOR, deliver } from './interaction.mjs'

const FIELDS = {
  shift_opinion: ['delta', 'toward', 'amount'],
  set_activity: ['value', 'multiplier'],
  inject_post: ['stance', 'text', 'influence', 'tie', 'boost'],
  exposure_boost: ['boost', 'stance', 'tolerance', 'duration', 'extra_slots']
}

export function validateIntervention (spec) {
  const fields = FIELDS[spec.type]
  if (!fields) throw new Error(`unknown intervention type: ${spec.type}`)
  const unknown = Object.keys(spec).filter(k => !['type', 'tick', 'target', ...fields].includes(k))
  if (unknown.length) throw new Error(`unknown fields for ${spec.type}: ${unknown.join(', ')}`)
  if (['inject_post', 'exposure_boost'].includes(spec.type) && !Number.isFinite(spec.stance)) throw new Error(`${spec.type} requires stance`)
  if (!Number.isInteger(spec.tick) || spec.tick < 0) throw new Error('intervention tick must be a non-negative integer')
  const fraction = spec.target?.fraction ?? 1
  if (!(fraction >= 0 && fraction <= 1)) throw new Error('target fraction must be between 0 and 1')
  if (spec.type === 'shift_opinion' && ('delta' in spec) === ('toward' in spec)) throw new Error('shift_opinion needs exactly one of delta or toward')
  if (spec.type === 'set_activity' && ('value' in spec) === ('multiplier' in spec)) throw new Error('set_activity needs exactly one of value or multiplier')
  return { ...spec }
}

// Python round(): halves go to the even integer.
export function roundHalfEven (x) {
  const f = Math.floor(x)
  return x - f === 0.5 ? (f % 2 === 0 ? f : f + 1) : Math.round(x)
}

export function selectTargets (world, target, rng) {
  let chosen = world.agents.map((_, i) => i)
  if (target.group !== undefined) chosen = chosen.filter(i => world.agents[i].group === target.group)
  if (target.fraction !== undefined) {
    rng.shuffle(chosen)
    chosen = chosen.slice(0, roundHalfEven(target.fraction * chosen.length))
  }
  return chosen.sort((a, b) => a - b)
}

const clip = (v, low = -1, high = 1) => Math.max(low, Math.min(high, v))

export function applyIntervention (world, spec, tick, rng) {
  const targets = selectTargets(world, spec.target ?? {}, rng)
  if (spec.type === 'shift_opinion') {
    for (const i of targets) {
      const agent = world.agents[i]
      agent.opinion = 'delta' in spec
        ? clip(agent.opinion + spec.delta)
        : clip(agent.opinion + (spec.amount ?? 0.5) * (spec.toward - agent.opinion))
    }
  } else if (spec.type === 'set_activity') {
    for (const i of targets) {
      const traits = world.agents[i].traits
      traits.activity = clip('value' in spec ? spec.value : traits.activity * spec.multiplier, 0, 1)
    }
  } else if (spec.type === 'inject_post') {
    const post = {
      id: world.posts.length, tick, author: CAMPAIGN_AUTHOR, stance: clip(spec.stance), text: spec.text ?? 'Campaign message',
      parent: null, reach: 0, endorsements: 0, depth: 0, influence: clip(spec.influence ?? 1, 0, 1), tie: spec.tie ?? 0.5
    }
    world.posts.push(post)
    for (const i of targets) deliver(world, post, i, 0, spec.boost ?? 1)
  } else {
    world.boosts.push({
      agents: new Set(targets), until: tick + (spec.duration ?? 24), boost: spec.boost ?? 1, stance: spec.stance,
      tolerance: spec.tolerance ?? 0.5, extraSlots: spec.extra_slots ?? 0
    })
  }
  return { type: spec.type, targets: targets.length }
}
