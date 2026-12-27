// Runs the experiment off the main thread. Cancel = the page terminates this worker.
import { runExperiment } from './engine/experiment.mjs'

self.onmessage = ({ data }) => {
  try {
    let last = 0
    const { population, runs } = runExperiment(data, p => {
      const now = Date.now()
      if (now - last > 80 || p.tick === p.ticks) {
        last = now
        self.postMessage({ type: 'progress', ...p })
      }
    })
    self.postMessage({ type: 'done', runs, agents: population.agents, edges: population.network.edgeCount })
  } catch (error) {
    self.postMessage({ type: 'error', message: error.message })
  }
}
