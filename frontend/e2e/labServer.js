import { spawn } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const launcher = fileURLToPath(new URL('./lab_backend.py', import.meta.url))
const backend = fileURLToPath(new URL('../../backend', import.meta.url))

// Starts the real backend on a scratch directory. LAB_E2E_PYTHON overrides the
// default "uv run" interpreter. Resolves to { error } if it cannot start.
export async function startBackend ({ port, frontendPort, timeout = 90000 }) {
  const dir = mkdtempSync(join(tmpdir(), 'socimorrow-lab-e2e-'))
  const env = { ...process.env, LAB_E2E_DIR: dir, FLASK_PORT: String(port), FRONTEND_PORT: String(frontendPort), PYTHONDONTWRITEBYTECODE: '1' }
  const [command, ...args] = process.env.LAB_E2E_PYTHON
    ? [process.env.LAB_E2E_PYTHON, launcher]
    : ['uv', 'run', '--no-sync', '--project', backend, 'python', launcher]
  const busy = await fetch(`http://127.0.0.1:${port}/health`).then(() => true, () => false)
  if (busy) return { error: `port ${port} is already in use`, stop: async () => {} }

  // Its own process group, so stop() also ends the python started by uv
  const child = spawn(command, args, { env, detached: true, stdio: ['ignore', 'pipe', 'pipe'] })
  let log = ''
  let exited = false
  for (const stream of [child.stdout, child.stderr]) stream.on('data', (chunk) => { log = (log + chunk).slice(-4000) })
  const done = new Promise((resolve) => {
    child.on('exit', () => { exited = true; resolve() })
    child.on('error', (error) => { exited = true; log += error.message; resolve() })
  })
  const stop = async () => {
    if (!exited) {
      try { process.kill(-child.pid, 'SIGTERM') } catch { /* already gone */ }
      const timer = setTimeout(() => { try { process.kill(-child.pid, 'SIGKILL') } catch { /* gone */ } }, 5000)
      await done
      clearTimeout(timer)
    }
    rmSync(dir, { recursive: true, force: true })
  }
  const deadline = Date.now() + timeout
  while (!exited && Date.now() < deadline) {
    if (await fetch(`http://127.0.0.1:${port}/health`).then((r) => r.ok, () => false)) return { dir, stop, log: () => log }
    await new Promise((resolve) => setTimeout(resolve, 300))
  }
  await stop()
  return { error: log || (exited ? 'the backend process exited at once' : 'the backend did not answer in time'), stop: async () => {} }
}
