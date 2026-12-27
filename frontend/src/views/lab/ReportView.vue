<template>
  <Disclaimer />
  <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
    <section class="panel" aria-labelledby="h-gen">
      <h2 id="h-gen">{{ $t('lab.report.generate') }}</h2>
      <form @submit.prevent="generate">
        <fieldset class="plain" :disabled="ctx.readOnly.value">
          <label class="check"><input v-model="narrative" type="checkbox" />{{ $t('lab.report.narrative') }}</label>
        </fieldset>
        <p v-if="action.error.value" class="error" role="alert">{{ action.error.value }}</p>
        <div class="actions">
          <button type="submit" class="btn" :disabled="action.busy.value || ctx.readOnly.value">{{ $t('lab.report.generateButton') }}</button>
          <label v-if="load.data.value.length > 1" class="inline">{{ $t('lab.report.history') }}<select :value="report?.id" @change="open($event.target.value)"><option v-for="r in load.data.value" :key="r.id" :value="r.id">{{ new Date(r.created_at).toLocaleString() }}</option></select></label>
        </div>
      </form>
      <h3>{{ $t('lab.report.export') }}</h3>
      <div class="actions">
        <button v-for="format in ['zip', 'json', 'csv']" :key="format" type="button" class="btn secondary" :disabled="action.busy.value" @click="exportAs(format)">{{ $t('lab.report.exportAs', { format: format.toUpperCase() }) }}</button>
        <button type="button" class="btn secondary" :disabled="action.busy.value || !report" @click="markdown">{{ $t('lab.report.exportAs', { format: 'MD' }) }}</button>
      </div>
    </section>

    <p v-if="!report" class="state">{{ $t('lab.report.empty') }}</p>
    <article v-else class="panel report">
      <p class="eyebrow">{{ $t('lab.report.title') }} · <code>{{ report.id }}</code></p>
      <h2>{{ c.title }}</h2>
      <p class="disclaimer">{{ c.disclaimer }}</p>
      <h3>{{ $t('lab.fields.question') }}</h3><p>{{ c.question }}</p>
      <h3>{{ $t('lab.fields.objective') }}</h3><p>{{ c.objective }}</p>

      <h3>{{ $t('lab.builder.hypotheses') }}</h3>
      <ul class="list">
        <li v-for="h in c.hypotheses" :key="h.id">
          {{ h.statement }} <span class="fine">(<code>{{ h.metric }}</code>, {{ h.direction }})</span>
          <ul><li v-for="o in h.outcomes" :key="o.scenario_id">{{ o.scenario }}: <strong>{{ o.outcome }}</strong>, {{ $t('lab.compare.difference') }} {{ formatNumber(o.difference) }}, 95% CI {{ formatCi(o.ci95) }} <KindTag :kind="o.kind" /> <Evidence :ids="o.evidence" /></li></ul>
        </li>
      </ul>

      <h3>{{ $t('lab.report.method') }}</h3>
      <ul class="list"><li v-for="(value, key) in c.method" :key="key">{{ value }}</li></ul>

      <h3>{{ $t('lab.population.title') }} <span class="badge">{{ $t('lab.population.synthetic') }}</span></h3>
      <p>{{ c.population.name }} · {{ c.population.size }} {{ $t('lab.population.agents') }} · {{ $t('lab.fields.seed') }} {{ c.population.seed }}</p>
      <p class="fine break">{{ $t('lab.population.hash') }} <code>{{ c.population.hash }}</code></p>

      <h3>{{ $t('lab.tabs.scenarios') }}</h3>
      <ul class="list"><li v-for="s in c.scenarios" :key="s.id">{{ s.name }} <span v-if="s.baseline" class="badge">{{ $t('lab.scenarios.baseline') }}</span> <span class="fine">{{ $t('lab.report.interventions', { n: s.interventions.length }) }} {{ Object.keys(s.parameters).length ? JSON.stringify(s.parameters) : '' }}</span></li></ul>

      <h3>{{ $t('lab.report.results') }}</h3>
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.report.results')">
        <table>
          <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th v-for="(m, key) in c.results.table[0].metrics" :key="key">{{ key }} <KindTag :kind="m.kind" /> <span class="fine">95% CI</span> <KindTag kind="estimate" /></th><th>{{ $t('lab.fields.evidence') }}</th></tr></thead>
          <tbody><tr v-for="r in c.results.table" :key="r.scenario_id"><th>{{ r.scenario }}</th><td v-for="(m, key) in r.metrics" :key="key">{{ formatNumber(m.mean) }} <span class="fine">{{ formatCi(m.ci95) }}</span></td><td class="wrap"><Evidence :ids="evidenceOf(r)" /></td></tr></tbody>
        </table>
      </div>

      <h3>{{ $t('lab.tabs.tournament') }}</h3>
      <p v-if="!c.tournament" class="fine">{{ $t('lab.report.noTournament') }}</p>
      <template v-else>
        <ol class="list"><li v-for="s in c.tournament.strategies" :key="s.scenario_id">{{ s.name }} · {{ formatNumber(s.weighted_sum) }} · {{ $t('lab.tournament.pFirst') }} {{ formatPercent(s.p_first) }} <KindTag kind="estimate" /></li></ol>
        <ul class="list"><li v-for="(r, i) in c.tournament.recommendation" :key="i">{{ r.text }} <Evidence :ids="r.evidence" /></li></ul>
      </template>

      <h3>{{ $t('lab.report.risks') }}</h3>
      <ul class="list"><li v-for="(r, i) in c.risks" :key="i">{{ r.text }} <Evidence :ids="r.evidence" /></li><li v-if="!c.risks.length" class="fine">{{ $t('common.none') }}</li></ul>
      <h3>{{ $t('lab.risk.limitations') }}</h3>
      <ul class="list"><li v-for="item in c.limitations" :key="item">{{ item }}</li></ul>
      <details>
        <summary>{{ $t('lab.report.reproducibility') }}</summary>
        <pre tabindex="0">{{ JSON.stringify(c.reproducibility, null, 2) }}</pre>
      </details>

      <aside v-if="c.llm_interpretation" class="llm" aria-labelledby="h-llm">
        <h3 id="h-llm">{{ $t('lab.report.llm') }}</h3>
        <p class="fine">{{ c.llm_interpretation.note }}</p>
        <p class="fine">{{ c.llm_interpretation.provider }} · {{ c.llm_interpretation.model }}</p>
        <!-- renderMarkdown escapes the model text before adding any tag -->
        <div v-if="c.llm_interpretation.text" v-html="renderMarkdown(c.llm_interpretation.text)"></div>
        <p v-else class="error">{{ $t('lab.report.llmUnavailable') }} {{ c.llm_interpretation.error }}</p>
      </aside>
    </article>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref, shallowRef } from 'vue'
import lab, { saveBlob } from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { formatCi, formatNumber, formatPercent } from '../../utils/labData'
import { renderMarkdown } from '../../utils/markdown'
import AsyncState from '../../components/lab/AsyncState.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'
import Evidence from '../../components/lab/Evidence.vue'
import KindTag from '../../components/lab/KindTag.vue'

const ctx = inject('experiment')
const report = shallowRef(null)
const narrative = ref(false)
const load = useLoad(async () => {
  const list = await lab.reports(ctx.id)
  list.sort((a, b) => b.created_at.localeCompare(a.created_at))
  report.value = list.length ? await lab.report(list[0].id) : null
  return list
})
const c = computed(() => report.value.content)
const evidenceOf = (row) => [...new Set(Object.values(row.metrics).flatMap((m) => m.evidence))]

const action = useAction()
const open = (id) => action.run(async () => { report.value = await lab.report(id) })
const generate = () => action.run(async () => {
  const created = await lab.createReport(ctx.id, { narrative: narrative.value })
  load.data.value = [created, ...load.data.value]
  report.value = created
  await ctx.refresh()
})
const exportAs = (format) => action.run(async () => saveBlob(await lab.exportExperiment(ctx.id, format), `${ctx.id}.${format}`))
const markdown = () => action.run(async () => saveBlob(await lab.reportMarkdown(report.value.id), `${report.value.id}.md`))
</script>
