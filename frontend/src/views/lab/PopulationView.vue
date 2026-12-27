<template>
  <p class="notice">{{ $t('lab.population.notice') }}</p>
  <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
    <section class="panel" aria-labelledby="h-pop">
      <h2 id="h-pop">{{ $t('lab.population.title') }} <span class="badge">{{ $t('lab.population.synthetic') }}</span></h2>
      <form @submit.prevent="preview">
        <fieldset :disabled="ctx.readOnly.value" class="plain">
          <div class="grid-fields">
            <label>{{ $t('lab.population.template') }}
              <select :value="''" @change="useTemplate($event.target.value); $event.target.value = ''">
                <option value="" disabled>{{ $t('lab.population.chooseTemplate') }}</option>
                <option v-for="p in load.data.value.templates" :key="p.key" :value="p.key">{{ p.key }}</option>
              </select>
            </label>
            <label>{{ $t('lab.population.name') }}<input v-model="name" maxlength="120" required /></label>
            <label>{{ $t('lab.population.size') }}<input v-model.number="spec.size" type="number" min="1" :max="load.data.value.meta.limits.max_agents" required /></label>
            <label>{{ $t('lab.fields.seed') }}<input v-model.number="seed" type="number" min="0" required /></label>
          </div>

          <h3>{{ $t('lab.population.groups') }}</h3>
          <fieldset v-for="(group, i) in spec.groups" :key="group.uid" class="box">
            <legend>{{ group.name || $t('lab.population.group', { n: i + 1 }) }}</legend>
            <div class="grid-fields">
              <label>{{ $t('lab.population.groupName') }}<input v-model="group.name" maxlength="60" required /></label>
              <label>{{ $t('lab.population.share') }}<input v-model.number="group.share" type="number" min="0" step="any" /></label>
              <template v-if="!group.opinion || group.opinion.type === 'normal'">
                <label>{{ $t('lab.population.opinionMean') }}<input :value="group.opinion?.mean" type="number" min="-1" max="1" step="any" @input="setOpinion(group, 'mean', $event)" /></label>
                <label>{{ $t('lab.population.opinionSd') }}<input :value="group.opinion?.std" type="number" min="0" max="10" step="any" @input="setOpinion(group, 'std', $event)" /></label>
              </template>
              <p v-else class="fine">{{ $t('lab.population.opinionDistribution', { type: group.opinion.type }) }}</p>
            </div>
            <details>
              <summary>{{ $t('lab.population.traits') }}</summary>
              <div class="grid-fields">
                <template v-for="trait in TRAITS" :key="trait">
                  <label>{{ $t(`lab.trait.${trait}`) }} · {{ $t('lab.population.mean') }}<input :value="group.traits?.[trait]?.mean" type="number" min="0" max="1" step="any" :placeholder="$t('lab.population.default')" @input="setTrait(group, trait, 'mean', $event)" /></label>
                  <label>{{ $t(`lab.trait.${trait}`) }} · {{ $t('lab.population.sd') }}<input :value="group.traits?.[trait]?.std" type="number" min="0" max="1" step="any" :placeholder="$t('lab.population.default')" @input="setTrait(group, trait, 'std', $event)" /></label>
                </template>
              </div>
            </details>
            <button type="button" class="btn secondary" @click="spec.groups.splice(i, 1)">{{ $t('lab.population.removeGroup', { name: group.name || i + 1 }) }}</button>
          </fieldset>
          <button type="button" class="btn secondary" :disabled="spec.groups.length >= 20" @click="addGroup">{{ $t('lab.population.addGroup') }}</button>

          <h3>{{ $t('lab.population.demographics') }}</h3>
          <div v-for="(row, i) in demographics" :key="row.uid" class="grid-fields box">
            <label>{{ $t('lab.population.attribute') }}<input v-model="row.key" maxlength="40" required /></label>
            <label class="wide">{{ $t('lab.population.weights') }}<input v-model="row.values" required placeholder="18-29:25, 30-44:35" /></label>
            <button type="button" class="btn secondary" @click="demographics.splice(i, 1)">{{ $t('lab.actions.delete') }}</button>
          </div>
          <button type="button" class="btn secondary" :disabled="demographics.length >= 10" @click="demographics.push({ uid: ++uid, key: '', values: '' })">{{ $t('lab.population.addAttribute') }}</button>

          <h3>{{ $t('lab.population.network') }}</h3>
          <div class="grid-fields">
            <label>{{ $t('lab.population.networkType') }}
              <select :value="spec.network.type" @change="spec.network = { type: $event.target.value }">
                <option v-for="(fields, type) in NETWORKS" :key="type" :value="type">{{ $t(`lab.network.${type}`) }}</option>
              </select>
            </label>
            <label v-for="field in NETWORKS[spec.network.type]" :key="field"><code>{{ field }}</code>
              <input :value="spec.network[field]" type="number" min="0" step="any" :placeholder="$t('lab.population.default')" @input="setNetwork(field, $event)" />
            </label>
          </div>
        </fieldset>
        <p v-if="previewing.error.value || saving.error.value" class="error" role="alert">{{ previewing.error.value || saving.error.value }}</p>
        <div class="actions">
          <button type="submit" class="btn secondary" :disabled="previewing.busy.value">{{ $t('lab.population.preview') }}</button>
          <button type="button" class="btn" :disabled="saving.busy.value || ctx.readOnly.value" @click="save">{{ $t('lab.population.save') }}</button>
          <span v-if="previewing.busy.value || saving.busy.value" class="fine" role="status">{{ $t('common.loading') }}</span>
        </div>
      </form>
    </section>

    <section v-if="shown" class="panel" aria-labelledby="h-preview" aria-live="polite">
      <h2 id="h-preview">{{ shown.saved ? $t('lab.population.saved') : $t('lab.population.previewTitle') }} <span class="badge">{{ $t('lab.population.synthetic') }}</span></h2>
      <p class="fine">{{ $t('lab.population.hash') }} <code class="break">{{ shown.hash }}</code></p>
      <div class="tiles">
        <div v-for="tile in tiles" :key="tile.label" class="tile"><strong>{{ tile.value }}</strong><span>{{ tile.label }}</span><KindTag :kind="shown.stats.kind" /></div>
      </div>
      <div class="grid-two">
        <BarChart v-if="opinions" :title="$t('lab.population.histogram')" kind="observed" :rows="opinions" />
        <BarChart :title="$t('lab.population.shares')" kind="heuristic" :rows="shareRows" :edges="[$t('lab.population.oppose'), $t('lab.population.support')]" />
        <BarChart :title="$t('lab.population.groupSizes')" kind="observed" :rows="groupRows" :edges="[groupRows[0]?.label, groupRows.length > 1 ? groupRows.at(-1).label : '']" />
        <BarChart v-for="(counts, key) in shown.stats.demographics" :key="key" :title="key" kind="observed" :rows="entries(counts)" :edges="[entries(counts)[0].label, entries(counts).at(-1).label]" />
      </div>
      <p v-if="!opinions" class="fine">{{ $t('lab.population.histogramLater') }}</p>

      <h3>{{ $t('lab.population.groupTable') }}</h3>
      <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.population.groupTable')">
        <table>
          <thead><tr><th>{{ $t('lab.population.groupName') }}</th><th>{{ $t('lab.population.agents') }}</th><th>{{ $t('lab.population.opinionMean') }}</th></tr></thead>
          <tbody><tr v-for="(g, key) in shown.stats.groups" :key="key"><th>{{ key }}</th><td>{{ g.count }}</td><td>{{ formatNumber(g.mean_opinion) }}</td></tr></tbody>
        </table>
      </div>

      <h3>{{ $t('lab.population.sample') }}</h3>
      <div class="table-scroll tall" tabindex="0" role="region" :aria-label="$t('lab.population.sample')">
        <table>
          <thead><tr><th>id</th><th>{{ $t('lab.population.groupName') }}</th><th>{{ $t('lab.population.opinion') }}</th><th v-for="trait in TRAITS" :key="trait">{{ $t(`lab.trait.${trait}`) }}</th><th>{{ $t('lab.population.demographics') }}</th></tr></thead>
          <tbody>
            <tr v-for="a in shown.sample" :key="a.id">
              <th>{{ a.id }}</th><td>{{ a.group }}</td><td>{{ formatNumber(a.opinion, 3) }}</td>
              <td v-for="trait in TRAITS" :key="trait">{{ formatNumber(a.traits[trait], 2) }}</td>
              <td>{{ Object.values(a.demographics).join(', ') }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { binRows, formatNumber, histogram, opinionShares } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import BarChart from '../../components/lab/BarChart.vue'
import KindTag from '../../components/lab/KindTag.vue'

const TRAITS = ['openness', 'conformity', 'activity', 'influence', 'stubbornness']
const NETWORKS = { small_world: ['k', 'beta'], random: ['avg_degree', 'p'], scale_free: ['m', 'reciprocity'], groups: ['p_in', 'p_out'] }
const SAMPLE = 25

const ctx = inject('experiment')
const { t } = useI18n()
let uid = 0
const spec = ref({ size: 300, groups: [], network: { type: 'small_world' } })
const demographics = ref([])
const name = ref('custom')
const seed = ref(ctx.experiment.value.base_seed)
const shown = shallowRef(null)

// The server's spec is edited in place so that fields without a control are kept
const fill = (source) => {
  const copy = JSON.parse(JSON.stringify(source))
  copy.groups = (copy.groups ?? []).map((g) => ({ ...g, uid: ++uid }))
  copy.network = copy.network?.type ? copy.network : { type: 'small_world', ...copy.network }
  demographics.value = Object.entries(copy.demographics ?? {}).map(([key, weights]) => ({
    uid: ++uid, key, values: Object.entries(weights).map(([n, w]) => `${n}:${w}`).join(', ')
  }))
  spec.value = copy
}

const payload = () => {
  const out = { ...spec.value, groups: spec.value.groups.map(({ uid: _, ...g }) => g) }
  out.demographics = Object.fromEntries(demographics.value.map((row) => [row.key.trim(), Object.fromEntries(
    row.values.split(',').filter((v) => v.trim()).map((part) => {
      const at = part.lastIndexOf(':')
      const weight = Number(part.slice(at + 1))
      if (at < 1 || !Number.isFinite(weight)) throw new Error(t('lab.population.badWeights', { name: row.key }))
      return [part.slice(0, at).trim(), weight]
    }))]))
  if (!out.groups.length) delete out.groups
  return { spec: out, seed: Number(seed.value) }
}

// Stored population: stats from the server, histogram from its stored agents
const showStored = async (id) => {
  const [population, agents] = await Promise.all([lab.population(id), lab.agents(id)])
  shown.value = { saved: true, hash: population.hash, stats: population.stats, sample: agents.slice(0, SAMPLE), opinions: agents.map((a) => a.opinion) }
  return population
}

const load = useLoad(async () => {
  const [templates, meta] = await Promise.all([lab.populationTemplates(), lab.meta()])
  const active = ctx.experiment.value.population_id
  if (active) {
    const population = await showStored(active)
    fill(population.spec)
    name.value = population.name
    seed.value = population.seed
  } else if (templates.length) {
    fill(templates[0].spec)
    name.value = templates[0].key
  }
  return { templates, meta }
})

const useTemplate = (key) => {
  const found = load.data.value.templates.find((p) => p.key === key)
  if (!found) return
  fill(found.spec)
  name.value = key
}
const addGroup = () => spec.value.groups.push({ uid: ++uid, name: `group_${spec.value.groups.length + 1}`, share: 0.2, opinion: { type: 'normal', mean: 0, std: 0.3 } })
const setIn = (object, key, event) => {
  if (event.target.value === '') delete object[key]
  else object[key] = Number(event.target.value)
}
const setOpinion = (group, key, event) => { group.opinion ??= { type: 'normal' }; setIn(group.opinion, key, event) }
const setTrait = (group, trait, key, event) => {
  group.traits ??= {}
  group.traits[trait] ??= { type: 'normal' }
  setIn(group.traits[trait], key, event)
  if (Object.keys(group.traits[trait]).length === 1) delete group.traits[trait]
}
const setNetwork = (field, event) => setIn(spec.value.network, field, event)

const previewing = useAction()
const preview = () => previewing.run(async () => {
  const result = await lab.previewPopulation(payload())
  shown.value = { saved: false, hash: result.hash, stats: result.stats, sample: result.sample, opinions: null }
})
const saving = useAction()
const save = () => saving.run(async () => {
  const population = await lab.createPopulation(ctx.id, { ...payload(), name: name.value })
  await showStored(population.id)
  await ctx.refresh()
})

const tiles = computed(() => {
  const s = shown.value.stats
  return [
    { label: t('lab.population.agents'), value: s.size },
    { label: t('lab.population.opinionMean'), value: formatNumber(s.opinion.mean, 3) },
    { label: t('lab.population.opinionSd'), value: formatNumber(s.opinion.sd, 3) },
    { label: t('lab.population.edges'), value: s.network.edges },
    { label: t('lab.population.meanFollowers'), value: formatNumber(s.network.mean_followers, 3) },
    { label: t('lab.population.maxFollowers'), value: s.network.max_followers }
  ]
})
const opinions = computed(() => shown.value.opinions && binRows(histogram(shown.value.opinions)))
const shareRows = computed(() => {
  const s = opinionShares(shown.value.stats.opinion)
  return ['oppose', 'neutral', 'support'].map((key) => ({ label: t(`lab.population.${key}`), value: s[key] }))
})
const entries = (counts) => Object.entries(counts).map(([label, value]) => ({ label, value }))
const groupRows = computed(() => Object.entries(shown.value.stats.groups).map(([label, g]) => ({ label, value: g.count })))
</script>
