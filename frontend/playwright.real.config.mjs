import { defineConfig, devices } from '@playwright/test'

// Real backend (started by the spec, on a scratch directory) behind the preview proxy.
// 4190 is unusable: browsers and Node refuse it as a "bad port".
export default defineConfig({
  testDir: './e2e',
  testMatch: 'lab-real.spec.js',
  outputDir: './test-results/real',
  forbidOnly: !!process.env.CI,
  workers: 1,
  reporter: 'list',
  timeout: 240000,
  expect: { timeout: 60000 },
  use: {
    ...devices['Desktop Chrome'],
    baseURL: 'http://127.0.0.1:4181',
    trace: 'retain-on-failure'
  },
  webServer: {
    command: 'npm run build && npx vite preview --host 127.0.0.1 --port 4181 --strictPort',
    url: 'http://127.0.0.1:4181',
    env: { FLASK_PORT: '4191' },
    reuseExistingServer: false,
    timeout: 180000
  }
})
