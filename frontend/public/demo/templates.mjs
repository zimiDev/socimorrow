// Fictional starting points. Every value can be edited in the page.
const group = (name, share, mean, std = 0.25) => ({ name, share, mean, std })
const strategy = (name, type, extra = {}) => ({ name, type, group: '', reach: 50, strength: 0.6, tick: 6, messages: 3, ...extra })

export const TEMPLATES = {
  pricing: {
    label: 'Pricing decision',
    question: 'Should the fictional Focusly app raise its monthly price, and how should it say so?',
    objective: 'Keep support high without splitting the user base.',
    topic: 'the new subscription price',
    size: 200, network: 'small_world', ticks: 48, replicates: 5, seed: 42,
    groups: [group('Budget users', 0.45, -0.4), group('Power users', 0.3, 0.3), group('Team buyers', 0.25, 0.05)],
    strategies: [
      strategy('Announce as planned', 'none'),
      strategy('Value-story campaign', 'campaign', { strength: 0.4, reach: 60 }),
      strategy('Loyalty discount', 'shift', { group: 'Budget users', strength: 0.25, reach: 70, tick: 8 })
    ]
  },
  launch: {
    label: 'Product launch',
    question: 'How should a fictional wearable be launched to a sceptical audience?',
    objective: 'Build support and conversation in the first two days.',
    topic: 'the new wearable',
    size: 250, network: 'scale_free', ticks: 48, replicates: 5, seed: 7,
    groups: [group('Early adopters', 0.2, 0.45), group('Mainstream', 0.55, 0), group('Privacy-minded', 0.25, -0.4)],
    strategies: [
      strategy('Quiet release', 'none'),
      strategy('Broad teaser campaign', 'campaign', { strength: 0.5, reach: 80, tick: 2 }),
      strategy('Seed early adopters', 'activity', { group: 'Early adopters', strength: 2, reach: 100, tick: 1 }),
      strategy('Privacy explainer', 'campaign', { group: 'Privacy-minded', strength: 0.05, reach: 90, tick: 4 })
    ]
  },
  policy: {
    label: 'Policy',
    question: 'A fictional city plans a car-free centre. Which rollout draws the least opposition?',
    objective: 'Reduce opposition while limiting polarization.',
    topic: 'the car-free centre',
    size: 300, network: 'groups', ticks: 60, replicates: 5, seed: 11,
    groups: [group('Residents', 0.45, 0.1, 0.35), group('Shop owners', 0.2, -0.45), group('Commuters', 0.35, -0.15, 0.3)],
    strategies: [
      strategy('Full ban at once', 'none'),
      strategy('Trial weekends campaign', 'campaign', { strength: 0.2, reach: 70, tick: 6, messages: 4 }),
      strategy('Delivery-window concession', 'shift', { group: 'Shop owners', strength: 0.3, reach: 60, tick: 10 })
    ]
  },
  marketing: {
    label: 'Marketing campaign',
    question: 'Which timing and tone work best for a fictional reusable-bottle campaign?',
    objective: 'Raise support and engagement with limited effort.',
    topic: 'the refill campaign',
    size: 200, network: 'random', ticks: 48, replicates: 5, seed: 23,
    groups: [group('Students', 0.4, 0.15, 0.3), group('Office workers', 0.4, -0.05, 0.3), group('Retirees', 0.2, -0.2)],
    strategies: [
      strategy('No campaign', 'none'),
      strategy('Early burst', 'campaign', { strength: 0.5, reach: 60, tick: 1 }),
      strategy('Evening push', 'campaign', { strength: 0.5, reach: 60, tick: 18 }),
      strategy('Bold claim', 'campaign', { strength: 0.95, reach: 60, tick: 1 })
    ]
  }
}

export function toInterventions (s, ticks) {
  if (s.type === 'none') return []
  const target = { fraction: s.reach / 100, ...(s.group ? { group: s.group } : {}) }
  if (s.type === 'shift') return [{ type: 'shift_opinion', tick: s.tick, delta: s.strength, target }]
  if (s.type === 'activity') return [{ type: 'set_activity', tick: s.tick, multiplier: s.strength, target }]
  const count = Array.from({ length: s.messages }, (_, i) => s.tick + i * 6).filter((t, i) => i === 0 || t < ticks)
  return count.map(tick => ({ type: 'inject_post', tick, stance: s.strength, target }))
}
