// Decision Lab REST client (/api/lab). `http` is an axios-like instance whose
// responses are already unwrapped to the body ({success, data}); injected so
// the client can be tested without a browser.

const seg = (value) => encodeURIComponent(String(value))
export const PAGE = 200

export const createLabApi = (http) => {
  const data = async (request) => (await request).data
  const get = (path, params) => data(http.get(`/api/lab${path}`, { params }))
  const post = (path, body = {}) => data(http.post(`/api/lab${path}`, body))
  const patch = (path, body) => data(http.patch(`/api/lab${path}`, body))
  const del = (path) => data(http.delete(`/api/lab${path}`))

  // Follows offset/total until every item of a paged list is loaded
  const all = async (path, params = {}, limit = PAGE) => {
    const items = []
    for (;;) {
      const page = await get(path, { ...params, offset: items.length, limit })
      items.push(...page.items)
      if (!page.items.length || items.length >= page.total) return items
    }
  }

  const blob = async (path, params) => {
    try {
      return await http.get(`/api/lab${path}`, { params, responseType: 'blob' })
    } catch (error) {
      const body = error.response?.data
      if (body && typeof body.text === 'function') {
        try { error.message = JSON.parse(await body.text()).error || error.message } catch { /* not JSON */ }
      }
      throw error
    }
  }

  return {
    meta: () => get('/meta'),
    templates: () => get('/templates'),
    populationTemplates: () => get('/population-templates'),
    providers: () => get('/providers'),
    testProvider: (provider) => post('/providers/test', provider ? { provider } : {}),

    workspaces: () => all('/workspaces'),
    createWorkspace: (body) => post('/workspaces', body),

    experiments: (params) => get('/experiments', params),
    experiment: (id) => get(`/experiments/${seg(id)}`),
    createExperiment: (body) => post('/experiments', body),
    updateExperiment: (id, body) => patch(`/experiments/${seg(id)}`, body),
    cloneExperiment: (id, body) => post(`/experiments/${seg(id)}/clone`, body),
    archiveExperiment: (id) => post(`/experiments/${seg(id)}/archive`),
    resumeExperiment: (id) => post(`/experiments/${seg(id)}/resume`),

    hypotheses: (id) => all(`/experiments/${seg(id)}/hypotheses`),
    createHypothesis: (id, body) => post(`/experiments/${seg(id)}/hypotheses`, body),
    updateHypothesis: (id, body) => patch(`/hypotheses/${seg(id)}`, body),
    deleteHypothesis: (id) => del(`/hypotheses/${seg(id)}`),

    previewPopulation: (body) => post('/populations/preview', body),
    createPopulation: (id, body) => post(`/experiments/${seg(id)}/populations`, body),
    population: (id) => get(`/populations/${seg(id)}`),
    agents: (id) => all(`/populations/${seg(id)}/agents`, {}, 1000),

    scenarios: (id) => all(`/experiments/${seg(id)}/scenarios`),
    createScenario: (id, body) => post(`/experiments/${seg(id)}/scenarios`, body),
    updateScenario: (id, body) => patch(`/scenarios/${seg(id)}`, body),
    deleteScenario: (id) => del(`/scenarios/${seg(id)}`),
    branchScenario: (id, body) => post(`/scenarios/${seg(id)}/branch`, body),
    addIntervention: (id, body) => post(`/scenarios/${seg(id)}/interventions`, body),
    deleteIntervention: (id) => del(`/interventions/${seg(id)}`),
    sweep: (id, body) => post(`/experiments/${seg(id)}/sweeps`, body),
    sensitivity: (id, params) => get(`/experiments/${seg(id)}/sensitivity`, params),

    runs: (id) => all(`/experiments/${seg(id)}/runs`),
    startRuns: (id, body) => post(`/experiments/${seg(id)}/runs`, body),
    run: (id) => get(`/runs/${seg(id)}`),
    controlRun: (id, action) => post(`/runs/${seg(id)}/${seg(action)}`),
    events: (id, cursor, limit = 2000) => get(`/runs/${seg(id)}/events`, { cursor, limit }),

    compare: (id) => get(`/experiments/${seg(id)}/compare`),
    compareCsv: (id) => blob(`/experiments/${seg(id)}/compare`, { format: 'csv' }),
    tournaments: (id) => all(`/experiments/${seg(id)}/tournaments`),
    createTournament: (id, body) => post(`/experiments/${seg(id)}/tournaments`, body),
    tournament: (id) => get(`/tournaments/${seg(id)}`),
    tournamentCsv: (id) => blob(`/tournaments/${seg(id)}`, { format: 'csv' }),
    reports: (id) => all(`/experiments/${seg(id)}/reports`),
    createReport: (id, body) => post(`/experiments/${seg(id)}/reports`, body),
    report: (id) => get(`/reports/${seg(id)}`),
    reportMarkdown: (id) => blob(`/reports/${seg(id)}`, { format: 'md' }),
    exportExperiment: (id, format) => blob(`/experiments/${seg(id)}/export`, { format }),
    evidence: (id) => get(`/evidence/${seg(id)}`)
  }
}
