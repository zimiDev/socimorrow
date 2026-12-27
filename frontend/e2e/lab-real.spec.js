// No mocks: the browser, the preview proxy and the real backend on a scratch database
import { test, expect } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { startBackend } from './labServer.js'
import { collectErrors } from './mock.js'

let server

test.beforeAll(async () => {
  server = await startBackend({ port: 4191, frontendPort: 4181 })
  if (server.error) console.warn(`Skipping the real end-to-end test, the backend could not start:\n${server.error}`)
})
test.afterAll(async () => { await server?.stop() })

test('experiment from template to exported report', async ({ page }) => {
  test.skip(!!server.error, `The backend could not start: ${server.error?.slice(-300)}`)
  const errors = collectErrors(page)
  const tab = (name) => page.getByRole('navigation', { name: 'Experiment sections' }).getByRole('link', { name, exact: true }).click()

  await page.goto('/')
  await expect(page.getByText('No experiments yet')).toBeVisible()
  await page.getByRole('radio', { name: /Pricing decision/ }).check()
  await page.getByRole('button', { name: 'Create experiment' }).click()
  await expect(page).toHaveURL(/\/experiments\/exp_[0-9a-f]{12}$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Pricing decision' })).toBeVisible()

  await tab('Population')
  await expect(page.getByRole('heading', { name: /Active population/ })).toBeVisible()
  await page.getByLabel('Number of agents').fill('100')
  await page.getByRole('button', { name: 'Preview', exact: true }).click()
  await expect(page.getByRole('heading', { name: /Preview \(not saved\)/ })).toBeVisible()
  await page.getByRole('button', { name: 'Save as active population' }).click()
  await expect(page.getByRole('heading', { name: /Active population/ })).toBeVisible()
  await expect(page.locator('.tile').filter({ hasText: 'Agents' }).locator('strong')).toHaveText('100')

  await tab('Scenarios')
  await page.getByLabel('Scenario name', { exact: true }).fill('Extra campaign')
  await page.getByRole('button', { name: 'Add scenario' }).click()
  const added = page.getByRole('region', { name: 'Extra campaign' })
  await added.getByText('Add intervention', { exact: true }).click()
  await added.getByLabel('stance', { exact: true }).fill('0.8')
  await added.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(added.getByText('Campaign post').first()).toBeVisible()
  await expect(added.getByRole('button', { name: /Delete intervention at tick 2/ })).toBeVisible()

  await tab('Live monitor')
  await page.getByLabel('Replicates per scenario').fill('2')
  await page.getByLabel('Ticks', { exact: true }).fill('12')
  await page.getByRole('button', { name: 'Start runs' }).click()
  await expect(page.getByText('8 of 8 runs finished')).toBeVisible({ timeout: 180000 })
  await expect(page.locator('.runs .status-completed')).toHaveCount(8)
  await expect(page.locator('.feed li').first()).toBeVisible()

  await tab('Comparison')
  await expect(page.getByRole('heading', { name: 'Scenario comparison' })).toBeVisible()
  await expect(page.getByRole('table').first().getByRole('row')).toHaveCount(5)

  await tab('Opinion dynamics')
  await expect(page.getByRole('img', { name: /Mean opinion over ticks/ })).toBeVisible()

  await tab('Risk & uncertainty')
  await expect(page.getByRole('heading', { name: 'Between-run variability' })).toBeVisible()

  await tab('Tournament')
  await page.getByRole('button', { name: 'Run tournament' }).click()
  await expect(page.locator('table.ranking tbody tr')).toHaveCount(4)
  await page.locator('.counter .chip:not(.more)').first().click()
  await expect(page.getByRole('dialog').locator('pre')).toContainText('"run_id"')
  await page.keyboard.press('Escape')

  await tab('Report')
  await page.getByRole('button', { name: 'Generate report' }).click()
  await expect(page.locator('article.report')).toContainText('not a forecast')

  for (const format of ['ZIP', 'MD', 'JSON', 'CSV']) {
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: `Export ${format}` }).click()
    const file = await (await download).path()
    const bytes = readFileSync(file)
    expect(bytes.length, format).toBeGreaterThan(50)
    if (format === 'ZIP') expect(bytes.subarray(0, 2).toString()).toBe('PK')
    if (format === 'MD') expect(bytes.toString()).toContain('# Decision report')
  }
  expect(errors).toEqual([])
})
