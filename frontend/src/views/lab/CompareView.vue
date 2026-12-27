<template>
  <Disclaimer />
  <AsyncState :loading="load.loading.value" :error="load.error.value" :status="load.status.value" :ready="!!load.data.value" :empty-text="$t('lab.noResults')" @retry="load.reload">
    <template #empty><router-link class="btn" :to="{ name: 'lab-run', params: { id: ctx.id } }">{{ $t('lab.tabs.run') }}</router-link></template>
    <section class="panel" aria-labelledby="h-cmp">
      <div class="panel-head">
        <h2 id="h-cmp">{{ $t('lab.compare.title') }}</h2>
        <button type="button" class="btn secondary" :disabled="exporting.busy.value" @click="csv">{{ $t('lab.actions.csv') }}</button>
      </div>
      <p class="fine">{{ load.data.value.method }}</p>
      <p v-if="exporting.error.value" class="error" role="alert">{{ exporting.error.value }}</p>
      <label class="inline">{{ $t('lab.fields.metric') }}<select v-model="metric"><option v-for="(m, key) in load.data.value.scenarios[0].metrics" :key="key" :value="key">{{ key }}</option></select></label>
      <div class="grid-two">
        <IntervalChart :title="`${metric} · ${$t('lab.compare.means')}`" :kind="kind" :rows="meanRows" />
        <IntervalChart v-if="effectRows.length" :title="`${metric} · ${$t('lab.compare.effects')}`" kind="estimate" :rows="effectRows" zero />
      </div>
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.compare.sideBySide')">
        <table>
          <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th>{{ $t('lab.compare.n') }}</th><th>{{ $t('lab.compare.mean') }}</th><th>{{ $t('lab.compare.sd') }}</th><th>95% CI <KindTag kind="estimate" /></th><th>{{ $t('lab.compare.differenceCi') }} <KindTag kind="estimate" /></th><th>{{ $t('lab.compare.difference') }}</th><th>Hedges' g</th><th>{{ $t('lab.fields.evidence') }}</th></tr></thead>
          <tbody>
            <tr v-for="s in load.data.value.scenarios" :key="s.scenario_id">
              <th>{{ s.name }} <span v-if="s.baseline" class="badge">{{ $t('lab.scenarios.baseline') }}</span></th>
              <td>{{ s.metrics[metric].n }}</td><td>{{ formatNumber(s.metrics[metric].mean) }}</td><td>{{ formatNumber(s.metrics[metric].sd) }}</td><td>{{ formatCi(s.metrics[metric].ci95) }}</td>
              <td>{{ formatCi(s.effects_vs_baseline?.[metric].ci95) }}</td><td>{{ formatNumber(s.effects_vs_baseline?.[metric].difference) }}</td><td>{{ formatNumber(s.effects_vs_baseline?.[metric].hedges_g) }}</td>
              <td class="wrap"><Evidence :ids="s.metrics[metric].evidence" /></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="fine">{{ $t('lab.compare.gNote') }}</p>
    </section>

    <section class="panel" aria-labelledby="h-all">
      <h2 id="h-all">{{ $t('lab.compare.all') }}</h2>
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.compare.all')">
        <table>
          <thead><tr><th>{{ $t('lab.fields.metric') }}</th><th v-for="s in load.data.value.scenarios" :key="s.scenario_id">{{ s.name }}</th></tr></thead>
          <tbody>
            <tr v-for="(m, key) in load.data.value.scenarios[0].metrics" :key="key">
              <th><code>{{ key }}</code> <span class="fine">{{ $t('lab.compare.mean') }}</span> <KindTag :kind="m.kind" /> <span class="fine">95% CI</span> <KindTag kind="estimate" /></th>
              <td v-for="s in load.data.value.scenarios" :key="s.scenario_id">{{ formatNumber(s.metrics[key].mean) }} <span class="fine">{{ formatCi(s.metrics[key].ci95) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import lab, { saveBlob } from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { formatCi, formatNumber, scenarioStyles } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'
import Evidence from '../../components/lab/Evidence.vue'
import IntervalChart from '../../components/lab/IntervalChart.vue'
import KindTag from '../../components/lab/KindTag.vue'

const ctx = inject('experiment')
const load = useLoad(() => lab.compare(ctx.id))
const metric = ref('mean_opinion')
const kind = computed(() => load.data.value.scenarios[0].metrics[metric.value].kind)
const rows = (list, pick) => {
  const styles = scenarioStyles(load.data.value.scenarios)
  return list.map((s) => ({ id: s.scenario_id, name: s.name, color: styles[s.scenario_id].color, ...pick(s) }))
}
const meanRows = computed(() => rows(load.data.value.scenarios, (s) => ({ value: s.metrics[metric.value].mean, ci: s.metrics[metric.value].ci95 })))
const effectRows = computed(() => rows(load.data.value.scenarios.filter((s) => s.effects_vs_baseline), (s) => ({ value: s.effects_vs_baseline[metric.value].difference, ci: s.effects_vs_baseline[metric.value].ci95 })))
const exporting = useAction()
const csv = () => exporting.run(async () => saveBlob(await lab.compareCsv(ctx.id), `${ctx.id}-compare.csv`))
</script>
