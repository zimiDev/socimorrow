<template>
  <Disclaimer />
  <AsyncState :loading="load.loading.value" :error="load.error.value" :status="load.status.value" :ready="!!load.data.value" :empty-text="$t('lab.noResults')" @retry="load.reload">
    <template #empty><router-link class="btn" :to="{ name: 'lab-run', params: { id: ctx.id } }">{{ $t('lab.tabs.run') }}</router-link></template>
    <section class="panel" aria-labelledby="h-var">
      <h2 id="h-var">{{ $t('lab.risk.variability') }}</h2>
      <label class="inline">{{ $t('lab.fields.metric') }}<select v-model="metric" @change="sensitivity.reload"><option v-for="(m, key) in load.data.value.comparison.scenarios[0].metrics" :key="key" :value="key">{{ key }}</option></select></label>
      <IntervalChart :title="$t('lab.risk.outcomes', { metric })" :kind="load.data.value.comparison.scenarios[0].metrics[metric].kind" :rows="outcomeRows" dots />
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.risk.variability')">
        <table>
          <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th>{{ $t('lab.compare.n') }}</th><th>{{ $t('lab.compare.mean') }}</th><th>{{ $t('lab.compare.sd') }} <KindTag kind="estimate" /></th><th>{{ $t('lab.risk.min') }}</th><th>{{ $t('lab.risk.max') }}</th><th>{{ $t('lab.risk.perSeed') }}</th></tr></thead>
          <tbody>
            <tr v-for="s in load.data.value.comparison.scenarios" :key="s.scenario_id">
              <th>{{ s.name }}</th><td>{{ s.metrics[metric].n }}</td><td>{{ formatNumber(s.metrics[metric].mean) }}</td><td>{{ formatNumber(s.metrics[metric].sd) }}</td><td>{{ formatNumber(s.metrics[metric].min) }}</td><td>{{ formatNumber(s.metrics[metric].max) }}</td>
              <td><span v-for="(value, seed) in s.metrics[metric].values" :key="seed" class="pair">{{ seed }}: {{ formatNumber(value) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel" aria-labelledby="h-sens">
      <h2 id="h-sens">{{ $t('lab.risk.sensitivity') }}</h2>
      <AsyncState :loading="sensitivity.loading.value" :error="sensitivity.error.value" :status="sensitivity.status.value" :ready="!!sensitivity.data.value" :empty="sensitivity.data.value && !tornado.length" :empty-text="$t('lab.risk.noSensitivity')" @retry="sensitivity.reload">
        <template #empty><router-link class="btn secondary" :to="{ name: 'lab-scenarios', params: { id: ctx.id } }">{{ $t('lab.risk.setupSweep') }}</router-link></template>
        <p class="fine">{{ sensitivity.data.value.method }}</p>
        <TornadoChart :title="$t('lab.risk.tornado', { metric })" :rows="tornado" />
      </AsyncState>
    </section>

    <section class="panel" aria-labelledby="h-lim">
      <h2 id="h-lim">{{ $t('lab.risk.limitations') }}</h2>
      <ul v-if="load.data.value.report" class="list"><li v-for="item in load.data.value.report.content.limitations" :key="item">{{ item }}</li></ul>
      <template v-else>
        <ul class="list"><li v-for="n in 4" :key="n">{{ $t(`lab.risk.limit${n}`) }}</li></ul>
        <p class="fine">{{ $t('lab.risk.limitationsFromReport') }}</p>
      </template>
    </section>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import lab from '../../api/lab'
import { useLoad } from '../../utils/useLoad'
import { formatNumber, scenarioStyles, tornadoRows } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'
import IntervalChart from '../../components/lab/IntervalChart.vue'
import KindTag from '../../components/lab/KindTag.vue'
import TornadoChart from '../../components/lab/TornadoChart.vue'

const ctx = inject('experiment')
const metric = ref('mean_opinion')
const load = useLoad(async () => {
  const [comparison, reports] = await Promise.all([lab.compare(ctx.id), lab.reports(ctx.id)])
  const latest = reports.sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
  return { comparison, report: latest ? await lab.report(latest.id) : null }
})
const sensitivity = useLoad(() => lab.sensitivity(ctx.id, { metric: metric.value }))
const tornado = computed(() => tornadoRows(sensitivity.data.value, metric.value))
const outcomeRows = computed(() => {
  const scenarios = load.data.value.comparison.scenarios
  const styles = scenarioStyles(scenarios)
  return scenarios.map((s) => {
    const m = s.metrics[metric.value]
    return { id: s.scenario_id, name: s.name, color: styles[s.scenario_id].color, value: m.mean, ci: m.ci95, points: Object.values(m.values).filter((v) => v !== null) }
  })
})
</script>
