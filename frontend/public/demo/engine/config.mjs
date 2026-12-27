// Subset of backend/app/engine/config.py DEFAULT_CONFIG used by the browser demo.
export const DEFAULT_CONFIG = {
  ticks: 48,
  topic: 'the proposal',
  clock: { tickHours: 1, startHour: 8 },
  activation: { diurnalAmplitude: 0.5, peakHour: 20 },
  feed: { size: 8, window: 24, halfLife: 6, wRecency: 1, wInfluence: 0.5, wHomophily: 0.5 },
  influence: { mu: 0.15, epsMin: 0.2, epsMax: 0.8, repulsion: false, rejectionThreshold: 1.2, muRepulsion: 0.05 },
  behavior: { basePost: 0.08, baseReply: 0.10, baseEndorse: 0.30, stanceNoise: 0.05 },
  metrics: { consensusBand: 0.1, consensusShare: 0.9, supportThreshold: 0.2 }
}

// Demo limits (the Python engine allows far more).
export const LIMITS = { minAgents: 10, maxAgents: 1000, minTicks: 1, maxTicks: 72, maxReplicates: 10, maxStrategies: 4, maxGroups: 4 }

export function makeConfig (overrides = {}) {
  const config = structuredClone(DEFAULT_CONFIG)
  for (const [key, value] of Object.entries(overrides)) {
    if (!(key in config)) throw new Error(`unknown configuration key: ${key}`)
    if (typeof config[key] === 'object') Object.assign(config[key], value)
    else config[key] = value
  }
  return config
}
