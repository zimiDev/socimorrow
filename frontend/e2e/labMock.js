import { readFileSync } from 'node:fs'

// Responses recorded from the real backend (pricing template, 12 ticks, 3 replicates)
export const lf = JSON.parse(readFileSync(new URL('./lab-fixtures.json', import.meta.url), 'utf8'))
export const EXP = lf.experiment.id

const page = (items) => ({ items, total: items.length, offset: 0, limit: 200 })
const e = `/experiments/${EXP}`
const routes = {
  'GET /meta': lf.meta,
  'GET /templates': lf.templates,
  'GET /population-templates': lf.populationTemplates,
  'GET /providers': lf.providers,
  'POST /providers/test': lf.providerTest,
  'GET /workspaces': lf.workspaces,
  'GET /experiments': lf.experiments,
  [`GET ${e}`]: lf.experiment,
  [`GET ${e}/hypotheses`]: lf.hypotheses,
  [`GET ${e}/scenarios`]: lf.scenarios,
  [`GET ${e}/runs`]: lf.runs,
  [`GET ${e}/compare`]: lf.compare,
  [`GET ${e}/sensitivity`]: lf.sensitivity,
  [`GET ${e}/tournaments`]: lf.tournaments,
  [`GET ${e}/reports`]: lf.reports,
  [`GET /populations/${lf.population.id}`]: lf.population,
  [`GET /populations/${lf.population.id}/agents`]: page(lf.agents.items),
  [`GET /tournaments/${lf.tournament.id}`]: lf.tournament,
  [`GET /reports/${lf.report.id}`]: lf.report
}

// `overrides` maps "METHOD /path" (under /api/lab) to data or to () => ({ status, body })
export async function mockLab (pageObject, overrides = {}) {
  const calls = []
  await pageObject.route((url) => url.pathname.startsWith('/api/'), async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const key = `${request.method()} ${url.pathname.replace('/api/lab', '')}`
    calls.push({ key, body: request.postDataJSON(), search: url.search })
    const send = (status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    const value = key in overrides ? overrides[key]
      : key in routes ? routes[key]
        : key.startsWith('GET /runs/') && key.endsWith('/events') ? (url.searchParams.get('cursor') === '0' ? lf.events : { events: [], next_cursor: lf.events.next_cursor, reset: false })
          : key.startsWith('GET /evidence/') ? lf.evidence
            : undefined
    if (value === undefined) return send(404, { success: false, error: `Unmocked ${key}` })
    if (typeof value === 'function') {
      const { status, body } = await value()
      return send(status, body)
    }
    return send(200, { success: true, data: value })
  })
  return calls
}

export const fail = (status, error) => () => ({ status, body: { success: false, error } })
export const none = { items: [], total: 0, offset: 0, limit: 200 }
