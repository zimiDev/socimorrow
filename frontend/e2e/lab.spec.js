import { test, expect } from '@playwright/test'
import { collectErrors } from './mock.js'
import { EXP, lf, mockLab, fail, none } from './labMock.js'

const e = `/experiments/${EXP}`
const DISCLAIMER = 'Synthetic simulation — not a forecast of real-world opinion'

// Every screen: its URL, something only real data produces, and the request whose failure it must report
const screens = [
  { name: 'dashboard', path: '/', ready: (p) => p.getByRole('heading', { level: 3, name: 'Pricing decision' }), request: 'GET /experiments' },
  { name: 'builder', path: e, ready: (p) => p.getByText(lf.hypotheses.items[0].statement), request: `GET ${e}/hypotheses` },
  { name: 'population', path: `${e}/population`, ready: (p) => p.getByRole('heading', { name: /Active population/ }), request: 'GET /population-templates' },
  { name: 'scenarios', path: `${e}/scenarios`, ready: (p) => p.getByRole('region', { name: 'Baseline', exact: true }), request: `GET ${e}/scenarios` },
  { name: 'monitor', path: `${e}/run`, ready: (p) => p.getByText('15 of 15 runs finished'), request: `GET ${e}/runs`, disclaimer: true },
  { name: 'tournament', path: `${e}/tournament`, ready: (p) => p.locator('table.ranking tbody tr').first(), request: `GET ${e}/tournaments`, disclaimer: true },
  { name: 'compare', path: `${e}/compare`, ready: (p) => p.getByRole('heading', { name: 'Scenario comparison' }), request: `GET ${e}/compare`, disclaimer: true },
  { name: 'dynamics', path: `${e}/dynamics`, ready: (p) => p.getByRole('img', { name: /Mean opinion over ticks/ }), request: `GET ${e}/compare`, disclaimer: true },
  { name: 'risk', path: `${e}/risk`, ready: (p) => p.getByRole('heading', { name: 'Between-run variability' }), request: `GET ${e}/compare`, disclaimer: true },
  { name: 'report', path: `${e}/report`, ready: (p) => p.locator('article.report'), request: `GET ${e}/reports`, disclaimer: true },
  { name: 'settings', path: '/settings', ready: (p) => p.getByRole('heading', { level: 3, name: /offline/ }), request: 'GET /providers' }
]

for (const screen of screens) {
  test.describe(screen.name, () => {
    test('renders API data without console errors', async ({ page }) => {
      await mockLab(page)
      const errors = collectErrors(page)
      await page.goto(screen.path)
      await expect(screen.ready(page)).toBeVisible()
      if (screen.disclaimer) await expect(page.getByText(DISCLAIMER)).toBeVisible()
      expect(errors).toEqual([])
    })

    test('shows loading, then an error with a working retry', async ({ page }) => {
      let release
      const held = new Promise((resolve) => { release = resolve })
      let down = true
      const original = { data: null }
      await mockLab(page, {
        [screen.request]: async () => {
          if (down) { await held; return { status: 500, body: { success: false, error: 'boom' } } }
          return { status: 200, body: { success: true, data: original.data } }
        }
      })
      original.data = {
        'GET /experiments': lf.experiments, [`GET ${e}/hypotheses`]: lf.hypotheses, 'GET /population-templates': lf.populationTemplates,
        [`GET ${e}/scenarios`]: lf.scenarios, [`GET ${e}/runs`]: lf.runs, [`GET ${e}/tournaments`]: lf.tournaments,
        [`GET ${e}/compare`]: lf.compare, [`GET ${e}/reports`]: lf.reports, 'GET /providers': lf.providers
      }[screen.request]
      await page.goto(screen.path)
      await expect(page.getByRole('status').filter({ hasText: 'Loading' }).first()).toBeVisible()
      release()
      const alert = page.getByRole('alert').filter({ hasText: 'boom' })
      await expect(alert).toBeVisible()
      down = false
      await alert.getByRole('button', { name: 'Retry' }).click()
      await expect(screen.ready(page)).toBeVisible()
      await expect(alert).toHaveCount(0)
    })

    for (const width of [390, 768, 1440, 1920]) {
      test(`fits ${width}px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 })
        await mockLab(page)
        await page.goto(screen.path)
        await expect(screen.ready(page)).toBeVisible()
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      })
    }
  })
}

test.describe('empty states', () => {
  const noResults = fail(409, 'no completed runs for the current design')
  for (const [path, overrides, text] of [
    ['/', { 'GET /experiments': none }, 'No experiments yet'],
    [e, { [`GET ${e}/hypotheses`]: none }, 'No hypotheses yet'],
    [`${e}/scenarios`, { [`GET ${e}/scenarios`]: none }, 'No scenarios yet'],
    [`${e}/run`, { [`GET ${e}/runs`]: none }, 'No runs yet'],
    [`${e}/tournament`, { [`GET ${e}/tournaments`]: none }, 'No tournament yet'],
    [`${e}/compare`, { [`GET ${e}/compare`]: noResults }, 'No completed runs for the current design'],
    [`${e}/dynamics`, { [`GET ${e}/compare`]: noResults }, 'No completed runs for the current design'],
    [`${e}/risk`, { [`GET ${e}/compare`]: noResults }, 'No completed runs for the current design'],
    [`${e}/risk`, { [`GET ${e}/sensitivity`]: { reference_id: 'x', method: 'm', parameters: [] } }, 'No one-at-a-time variations'],
    [`${e}/report`, { [`GET ${e}/reports`]: none }, 'No report yet']
  ]) {
    test(`${path}: ${text}`, async ({ page }) => {
      await mockLab(page, overrides)
      await page.goto(path)
      await expect(page.getByText(text).first()).toBeVisible()
    })
  }

  test('population without a saved snapshot offers templates and a preview', async ({ page }) => {
    const calls = await mockLab(page, { [`GET ${e}`]: { ...lf.experiment, population_id: null }, 'POST /populations/preview': lf.preview })
    await page.goto(`${e}/population`)
    await page.getByLabel('Start from a template').selectOption('community')
    await page.getByRole('button', { name: 'Preview', exact: true }).click()
    await expect(page.getByRole('heading', { name: /Preview \(not saved\)/ })).toBeVisible()
    await expect(page.getByRole('img', { name: /Opinion distribution/ })).toBeVisible()
    await expect(page.getByText('Synthetic population', { exact: true }).first()).toBeVisible()
    const sent = calls.find((c) => c.key === 'POST /populations/preview').body
    expect(sent.spec.network.type).toBe('scale_free')
    expect(sent.spec.groups.map((g) => g.name)).toContain('lurkers')
    expect(JSON.stringify(sent)).not.toContain('uid')
  })

  test('unknown experiment shows the API error', async ({ page }) => {
    await mockLab(page, { 'GET /experiments/exp_000000000000': fail(404, 'Experiment not found') })
    await page.goto('/experiments/exp_000000000000')
    await expect(page.getByRole('alert')).toContainText('Experiment not found')
  })
})

test('run controls and cursor polling follow run state', async ({ page }) => {
  let status = 'running'
  const run = () => ({ ...lf.runs.items[0], status, requested: null, progress: { tick: status === 'completed' ? 12 : 4, total: 12, fraction: 0.3 } })
  const calls = await mockLab(page, {
    [`GET ${e}/runs`]: () => ({ status: 200, body: { success: true, data: { items: [run()], total: 1, offset: 0, limit: 200 } } }),
    [`POST /runs/${lf.runs.items[0].id}/pause`]: () => { status = 'paused'; return { status: 202, body: { success: true, data: run() } } },
    [`POST /runs/${lf.runs.items[0].id}/resume`]: () => { status = 'completed'; return { status: 202, body: { success: true, data: run() } } }
  })
  await page.goto(`${e}/run`)
  await page.getByRole('button', { name: /^Pause (Baseline|.+) 1$/ }).first().click()
  await expect(page.locator('.runs .status-paused')).toBeVisible()
  await page.getByRole('button', { name: /^Resume (?!all)/ }).click()
  await expect(page.locator('.runs .status-completed')).toBeVisible()
  const cursors = () => calls.filter((c) => c.key.endsWith('/events')).map((c) => new URLSearchParams(c.search).get('cursor'))
  expect(cursors()[0]).toBe('0')
  await expect.poll(cursors).toContain(String(lf.events.next_cursor))
})

test('evidence opens from the keyboard and Escape returns focus', async ({ page }) => {
  await mockLab(page)
  await page.goto(`${e}/tournament`)
  const chip = page.locator('.evidence button.chip').first()
  await chip.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog').locator('pre')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toBeHidden()
  await expect(chip).toBeFocused()
})

test('report text cannot inject markup and model text is separated', async ({ page }) => {
  const payload = '<img src=x onerror="window.__pwned=1">'
  const content = { ...lf.report.content, title: payload, question: payload, llm_interpretation: { ...lf.report.content.llm_interpretation, text: `**bold** ${payload}` } }
  await mockLab(page, { [`GET /reports/${lf.report.id}`]: { ...lf.report, content } })
  await page.goto(`${e}/report`)
  const model = page.getByRole('complementary', { name: /LLM interpretation — not evidence/ })
  await expect(model.locator('strong')).toHaveText('bold')
  await expect(model).toContainText('<img src=x')
  await expect(page.locator('img[src="x"]')).toHaveCount(0)
  expect(await page.evaluate(() => window.__pwned)).toBeUndefined()
})

test('settings tests a provider and links to the legacy pipeline', async ({ page }) => {
  await mockLab(page)
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Test connection: offline' }).click()
  await expect(page.getByText(/Connected in/)).toBeVisible()
  await expect(page.locator('input')).toHaveCount(0)
  await page.getByRole('link', { name: 'Legacy document pipeline (optional, requires Zep + LLM keys)' }).click()
  await expect(page).toHaveURL(/\/legacy$/)
})

test('the current tab stays visible and the legacy home fits on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await mockLab(page, { 'GET /simulation/history': [] })
  await page.goto(`${e}/report`)
  await expect(page.getByRole('navigation', { name: 'Experiment sections' }).getByRole('link', { name: 'Report' })).toBeInViewport()
  await page.goto('/legacy')
  await expect(page.getByRole('link', { name: 'Decision Lab' })).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('dashboard takes the counts from the list request', async ({ page }) => {
  const calls = await mockLab(page)
  await page.goto('/')
  await expect(page.locator('.card').first().locator('.counts')).toContainText(String(lf.experiment.counts.runs))
  expect(calls.filter((c) => c.key.startsWith('GET /experiments/'))).toEqual([])
})

test('a tournament the server marks outdated is flagged', async ({ page }) => {
  await mockLab(page, { [`GET /tournaments/${lf.tournament.id}`]: { ...lf.tournament, outdated: true } })
  await page.goto(`${e}/tournament`)
  await expect(page.locator('.notice[role="status"]')).toBeVisible()
})

test('integer parameters use whole steps', async ({ page }) => {
  await mockLab(page)
  await page.goto(`${e}/scenarios`)
  const region = page.getByRole('region', { name: 'Baseline', exact: true })
  await region.getByRole('button', { name: /^Edit/ }).click()
  await region.getByRole('button', { name: /override/i }).click()
  const select = region.getByLabel('Parameter')
  const value = region.getByLabel(/^Value/)
  await select.selectOption('feed.size')
  await expect(value).toHaveAttribute('step', '1')
  await select.selectOption('influence.mu')
  await expect(value).toHaveAttribute('step', 'any')
})

test('dashboard clones and archives through the API', async ({ page }) => {
  const id = lf.experiments.items[0].id
  const calls = await mockLab(page, { [`POST /experiments/${id}/clone`]: lf.experiment, [`POST /experiments/${id}/archive`]: fail(409, "cancel or pause the experiment's active runs first") })
  await page.goto('/')
  const card = page.locator('.card').first()
  await card.getByRole('button', { name: /^Clone/ }).click()
  await expect.poll(() => calls.filter((c) => c.key === 'GET /experiments').length).toBe(2)
  await card.getByRole('button', { name: /^Archive/ }).click()
  await expect(page.getByRole('alert')).toContainText('active runs')
})

test('language-model agents cannot be chosen while the provider is offline', async ({ page }) => {
  await mockLab(page)
  await page.goto(`/experiments/${EXP}/run`)
  await expect(page.getByText('the offline provider only produces placeholders')).toBeVisible()
  await expect(page.getByLabel('Agent policy').locator('option[value="llm"]')).toBeDisabled()
})

test('lab and legacy pages link to the source code', async ({ page }) => {
  await mockLab(page, { 'GET /meta': { ...lf.meta, source_url: 'https://example.org/fork' } })
  await page.goto('/')
  await expect(page.getByRole('link', { name: 'Source code (AGPL-3.0)' })).toHaveAttribute('href', 'https://example.org/fork')
  await page.goto('/legacy')
  await expect(page.getByRole('link', { name: 'Source code (AGPL-3.0)' })).toBeVisible()
})
