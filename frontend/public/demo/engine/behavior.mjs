// Port of the rule policy in backend/app/engine/behavior.py.
export const ACTIONS = ['post', 'reply', 'endorse', 'ignore']

export const TEMPLATES = [
  ['I am firmly against {topic}. The downsides are too serious.', 'No to {topic}. I do not see how this ends well.', '{topic} is a mistake and I will not support it.'],
  ['I have doubts about {topic}.', 'Not convinced by {topic} so far.', 'Leaning against {topic} until the concerns are answered.'],
  ['I can see both sides of {topic}.', 'Still undecided on {topic}. I want more information.', '{topic}: some points for, some against.'],
  ['Leaning in favour of {topic}.', '{topic} looks promising to me.', 'I am cautiously positive about {topic}.'],
  ['Fully behind {topic}. This is the right move.', '{topic} has my strong support.', 'Yes to {topic}. The benefits are clear.']
]

export function stanceBin (s) {
  return s < -0.6 ? 0 : s < -0.2 ? 1 : s <= 0.2 ? 2 : s <= 0.6 ? 3 : 4
}

export function probabilities (ctx, cfg) {
  const t = ctx.traits, extremity = Math.abs(ctx.opinion)
  let post = cfg.basePost * (0.5 + t.influence) * (0.5 + extremity) * (0.5 + ctx.confidence)
  let reply = ctx.feed.length ? cfg.baseReply * (0.5 + t.openness) * (0.5 + extremity) : 0
  let endorse = ctx.feed.some(i => Math.abs(i.stance - ctx.opinion) < ctx.epsilon) ? cfg.baseEndorse * (0.5 + t.conformity) : 0
  const total = post + reply + endorse
  if (total > 1) { post /= total; reply /= total; endorse /= total }
  return { post, reply, endorse, ignore: Math.max(0, 1 - post - reply - endorse) }
}

export function decide (ctx, cfg, rng) {
  const p = probabilities(ctx, cfg)
  const action = ACTIONS[rng.weightedIndex(ACTIONS.map(a => p[a]))]
  if (action === 'ignore') return { action }
  if (action === 'endorse') {
    let best = ctx.feed[0]
    for (const item of ctx.feed) if (Math.abs(item.stance - ctx.opinion) < Math.abs(best.stance - ctx.opinion)) best = item
    return { action, target: best.postId }
  }
  const target = action === 'reply' ? rng.choice(ctx.feed).postId : null
  const stance = Math.max(-1, Math.min(1, ctx.opinion + rng.gauss(0, cfg.stanceNoise)))
  const raw = rng.choice(TEMPLATES[stanceBin(stance)]).replaceAll('{topic}', () => ctx.topic)
  return { action, target, stance, text: raw.charAt(0).toUpperCase() + raw.slice(1) }
}
