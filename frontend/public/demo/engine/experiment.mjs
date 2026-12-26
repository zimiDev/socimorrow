// Port of backend/app/engine/experiment.py: scenarios x replicates on one shared population.
// Replicate r of every scenario uses seed base_seed + r (common random numbers).
import { buildPopulation } from './population.mjs'
import { simulate } from './simulation.mjs'
import { LIMITS } from './config.mjs'
import { validateIntervention } from './interventions.mjs'

export function validateExperiment ({ scenarios, replications }) {
  if (!Number.isInteger(replications) || replications < 1 || replications > LIMITS.maxReplicates) throw new Error(`replicates must be 1 to ${LIMITS.maxReplicates}`)
  if (!scenarios?.length || scenarios.length > LIMITS.maxStrategies) throw new Error(`1 to ${LIMITS.maxStrategies} strategies are required`)
  if (new Set(scenarios.map(s => s.name)).size !== scenarios.length) throw new Error('strategy names must be unique')
  for (const s of scenarios) (s.interventions ?? []).forEach(validateIntervention)
}

export function runExperiment (design, onProgress) {
  const { population: spec, scenarios, replications, baseSeed = 0, populationSeed = baseSeed, config = {} } = design
  validateExperiment(design)
  const population = buildPopulation(spec, populationSeed)
  const total = scenarios.length * replications
  const runs = []
  for (const scenario of scenarios) {
    for (let r = 0; r < replications; r++) {
      const result = simulate(population, config, {
        seed: baseSeed + r,
        interventions: scenario.interventions ?? [],
        record: r === 0, // trajectories for agent inspection: first replicate only
        onTick: (tick, ticks) => onProgress?.({ done: runs.length + tick / ticks, total, scenario: scenario.name, replicate: r, tick, ticks })
      })
      runs.push({ scenario: scenario.name, replicate: r, seed: baseSeed + r, ...result })
    }
  }
  return { population, runs }
}
