<template>
  <Disclaimer />
  <AsyncState :loading="load.loading.value" :error="load.error.value" :status="load.status.value" :ready="!!load.data.value" :empty-text="$t('lab.noResults')" @retry="load.reload">
    <template #empty><router-link class="btn" :to="{ name: 'lab-run', params: { id: ctx.id } }">{{ $t('lab.tabs.run') }}</router-link></template>
    <fieldset class="box toggles">
      <legend>{{ $t('lab.dynamics.scenarios') }}</legend>
      <label v-for="s in load.data.value.scenarios" :key="s.scenario_id" class="check"><input type="checkbox" :checked="!hidden.includes(s.scenario_id)" @change="toggle(s.scenario_id)" />{{ s.name }}</label>
    </fieldset>
    <section v-for="group in groups" :key="group.title" class="panel" :aria-label="$t(group.title)">
      <h2>{{ $t(group.title) }}</h2>
      <p class="fine">{{ $t(group.help) }}</p>
      <div class="grid-two">
        <LineChart v-for="m in group.metrics" :key="m.key" :title="$t(`lab.series.${m.key}`)" :kind="m.kind" :series="series(m.key)" />
      </div>
    </section>

    <section class="panel" aria-labelledby="h-dist">
      <h2 id="h-dist">{{ $t('lab.dynamics.distribution') }}</h2>
      <p class="fine">{{ $t('lab.dynamics.distributionHelp') }}</p>
      <div class="grid-two">
        <BarChart v-for="s in visible" :key="s.scenario_id" :title="s.name" :kind="s.opinion_histogram.kind" :rows="binRows(s.opinion_histogram.mean_counts)" :color="styles[s.scenario_id].color" />
      </div>
    </section>

    <section class="panel" aria-labelledby="h-clusters">
      <h2 id="h-clusters">{{ $t('lab.dynamics.clusters') }} <KindTag kind="heuristic" /></h2>
      <p class="fine">{{ $t('lab.dynamics.clustersHelp') }}</p>
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.dynamics.clusters')">
        <table>
          <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th>{{ $t('lab.dynamics.rank') }}</th><th>{{ $t('lab.dynamics.size') }}</th><th>{{ $t('lab.dynamics.behaviour') }}</th></tr></thead>
          <tbody>
            <template v-for="s in visible" :key="s.scenario_id">
              <tr v-for="c in s.behaviour_clusters" :key="`${s.scenario_id}-${c.rank}`">
                <th>{{ s.name }}</th><td>{{ c.rank }}</td><td>{{ formatNumber(c.mean_size) }}</td>
                <td><span v-for="(value, key) in c.mean_behaviour" :key="key" class="pair">{{ key }} {{ formatNumber(value, 3) }}</span></td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </section>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref } from 'vue'
import lab from '../../api/lab'
import { useLoad } from '../../utils/useLoad'
import { binRows, dynamicsSeries, formatNumber, scenarioStyles } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import BarChart from '../../components/lab/BarChart.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'
import KindTag from '../../components/lab/KindTag.vue'
import LineChart from '../../components/lab/LineChart.vue'

const groups = [
  { title: 'lab.dynamics.opinion', help: 'lab.dynamics.opinionHelp', metrics: [{ key: 'mean_opinion', kind: 'observed' }, { key: 'share_support', kind: 'heuristic' }, { key: 'share_oppose', kind: 'heuristic' }] },
  { title: 'lab.dynamics.polarization', help: 'lab.dynamics.polarizationHelp', metrics: [{ key: 'variance', kind: 'observed' }, { key: 'consensus', kind: 'heuristic' }] },
  { title: 'lab.dynamics.diffusion', help: 'lab.dynamics.diffusionHelp', metrics: [{ key: 'reach', kind: 'observed' }, { key: 'active_agents', kind: 'observed' }] }
]

const ctx = inject('experiment')
const load = useLoad(async () => {
  const data = await lab.compare(ctx.id)
  // Six colours; further scenarios (large sweeps) start hidden
  hidden.value = data.scenarios.slice(7).map((s) => s.scenario_id)
  return data
})
const hidden = ref([])
const toggle = (id) => { hidden.value = hidden.value.includes(id) ? hidden.value.filter((x) => x !== id) : [...hidden.value, id] }
const styles = computed(() => scenarioStyles(load.data.value.scenarios))
const visible = computed(() => load.data.value.scenarios.filter((s) => !hidden.value.includes(s.scenario_id)))
const series = (metric) => dynamicsSeries(load.data.value, metric).filter((s) => !hidden.value.includes(s.id))
</script>
