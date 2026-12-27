<template>
  <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
    <p v-if="action.error.value" class="error sticky" role="alert">{{ action.error.value }}</p>
    <section class="panel" aria-labelledby="h-timeline">
      <h2 id="h-timeline">{{ $t('lab.scenarios.timeline') }}</h2>
      <p class="fine">{{ $t('lab.scenarios.timelineHelp', { ticks }) }}</p>
      <p v-if="!load.data.value.scenarios.length" class="fine">{{ $t('lab.scenarios.empty') }}</p>
      <Timeline v-else :scenarios="load.data.value.scenarios" :ticks="ticks" :styles="scenarioStyles(load.data.value.scenarios)" />
    </section>

    <section v-for="s in load.data.value.scenarios" :key="s.id" class="panel scenario" :aria-label="s.name">
      <div class="panel-head">
        <h2>{{ s.name }} <span v-if="s.baseline" class="badge">{{ $t('lab.scenarios.baseline') }}</span><span v-if="s.sweep" class="badge">{{ $t('lab.scenarios.sweep') }}</span></h2>
        <div class="actions">
          <button type="button" class="btn secondary" :disabled="readOnly" :aria-expanded="editing === s.id" @click="startEdit(s)">{{ $t('lab.actions.edit') }}</button>
          <button type="button" class="btn secondary" :disabled="readOnly" :aria-expanded="branching === s.id" @click="startBranch(s)">{{ $t('lab.scenarios.branch') }}</button>
          <button type="button" class="btn secondary" :disabled="readOnly || action.busy.value" :aria-label="`${$t('lab.actions.delete')}: ${s.name}`" @click="act(() => lab.deleteScenario(s.id))">{{ $t('lab.actions.delete') }}</button>
        </div>
      </div>
      <p class="fine">{{ s.description }}</p>

      <form v-if="branching === s.id" class="box" @submit.prevent="branch(s)">
        <label>{{ $t('lab.scenarios.branchName') }}<input v-model="branchName" required maxlength="120" /></label>
        <button type="submit" class="btn" :disabled="action.busy.value">{{ $t('lab.scenarios.createBranch') }}</button>
      </form>

      <form v-if="editing === s.id" class="box" @submit.prevent="saveEdit(s)">
        <div class="grid-fields">
          <label>{{ $t('lab.fields.name') }}<input v-model="draft.name" required maxlength="120" /></label>
          <label class="wide">{{ $t('lab.fields.description') }}<input v-model="draft.description" maxlength="2000" /></label>
        </div>
        <h3>{{ $t('lab.scenarios.overrides') }}</h3>
        <div v-for="(row, i) in draft.parameters" :key="i" class="grid-fields">
          <label>{{ $t('lab.scenarios.parameter') }}
            <select v-model="row.key" required><option v-for="(bounds, key) in parameters" :key="key" :value="key">{{ key }}</option></select>
          </label>
          <label v-if="row.key && !parameters[row.key]">{{ $t('lab.fields.value') }}<select v-model="row.value"><option :value="true">true</option><option :value="false">false</option></select></label>
          <label v-else>{{ $t('lab.fields.value') }} <span v-if="parameters[row.key]" class="fine">({{ parameters[row.key].join(' – ') }})</span>
            <input v-model.number="row.value" type="number" :step="types[row.key] === 'integer' ? 1 : 'any'" required :min="parameters[row.key]?.[0]" :max="parameters[row.key]?.[1]" />
          </label>
          <button type="button" class="btn secondary" @click="draft.parameters.splice(i, 1)">{{ $t('lab.actions.delete') }}</button>
        </div>
        <div class="actions">
          <button type="button" class="btn secondary" @click="draft.parameters.push({ key: '', value: 0 })">{{ $t('lab.scenarios.addOverride') }}</button>
          <button type="submit" class="btn" :disabled="action.busy.value">{{ $t('lab.actions.save') }}</button>
        </div>
      </form>
      <p v-else-if="Object.keys(s.parameters).length" class="chips"><code v-for="(value, key) in s.parameters" :key="key" class="chip">{{ key }} = {{ value }}</code></p>

      <ul class="rows">
        <li v-for="item in s.interventions" :key="item.id" class="row-item">
          <div>
            <p><strong>{{ $t('lab.chart.tick') }} {{ item.spec.tick }}</strong> · {{ $t(`lab.intervention.${item.spec.type}`) }}</p>
            <p class="fine break">{{ describe(item.spec) }}</p>
          </div>
          <button type="button" class="btn secondary" :disabled="readOnly || action.busy.value" :aria-label="$t('lab.scenarios.removeIntervention', { tick: item.spec.tick, name: s.name })" @click="act(() => lab.deleteIntervention(item.id))">{{ $t('lab.actions.delete') }}</button>
        </li>
        <li v-if="!s.interventions.length" class="fine">{{ $t('lab.scenarios.noInterventions') }}</li>
      </ul>

      <details v-if="!readOnly">
        <summary>{{ $t('lab.scenarios.addIntervention') }}</summary>
        <InterventionForm :groups="load.data.value.groups" :ticks="ticks" :busy="action.busy.value" @add="(spec) => act(() => lab.addIntervention(s.id, spec))" />
      </details>
    </section>

    <section class="panel" aria-labelledby="h-add">
      <h2 id="h-add">{{ $t('lab.scenarios.add') }}</h2>
      <form @submit.prevent="create">
        <fieldset class="plain grid-fields" :disabled="readOnly">
          <label>{{ $t('lab.scenarios.newName') }}<input v-model="added.name" required maxlength="120" /></label>
          <label class="wide">{{ $t('lab.fields.description') }}<input v-model="added.description" maxlength="2000" /></label>
          <label v-if="!load.data.value.scenarios.some(s => s.baseline)" class="check"><input v-model="added.baseline" type="checkbox" />{{ $t('lab.scenarios.baseline') }}</label>
        </fieldset>
        <button type="submit" class="btn" :disabled="action.busy.value || readOnly">{{ $t('lab.scenarios.create') }}</button>
      </form>
    </section>

    <section class="panel" aria-labelledby="h-sweep">
      <h2 id="h-sweep">{{ $t('lab.scenarios.sweeps') }}</h2>
      <p class="fine">{{ $t('lab.scenarios.sweepHelp') }} <router-link :to="{ name: 'lab-risk', params: { id: ctx.id } }">{{ $t('lab.tabs.risk') }}</router-link></p>
      <form @submit.prevent="runSweep">
        <fieldset class="plain" :disabled="readOnly">
          <div v-for="(row, i) in sweep.rows" :key="i" class="grid-fields">
            <label>{{ $t('lab.scenarios.parameter') }}
              <select v-model="row.key" required><option v-for="(bounds, key) in parameters" v-show="bounds" :key="key" :value="key" :disabled="!bounds">{{ key }}</option></select>
            </label>
            <label class="wide">{{ $t('lab.scenarios.values') }} <span v-if="parameters[row.key]" class="fine">({{ parameters[row.key].join(' – ') }})</span>
              <input v-model="row.values" required placeholder="0.05, 0.3" />
            </label>
            <button v-if="sweep.rows.length > 1" type="button" class="btn secondary" @click="sweep.rows.splice(i, 1)">{{ $t('lab.actions.delete') }}</button>
          </div>
          <div class="grid-fields">
            <label>{{ $t('lab.scenarios.mode') }}<select v-model="sweep.mode"><option value="one_at_a_time">{{ $t('lab.scenarios.oneAtATime') }}</option><option value="grid">{{ $t('lab.scenarios.grid') }}</option></select></label>
            <label>{{ $t('lab.scenarios.base') }}<select v-model="sweep.base"><option value="">{{ $t('lab.scenarios.baseline') }}</option><option v-for="s in load.data.value.scenarios.filter(s => !s.baseline)" :key="s.id" :value="s.id">{{ s.name }}</option></select></label>
          </div>
        </fieldset>
        <div class="actions">
          <button type="button" class="btn secondary" :disabled="readOnly || sweep.rows.length >= 6" @click="sweep.rows.push({ key: '', values: '' })">{{ $t('lab.scenarios.addParameter') }}</button>
          <button type="submit" class="btn" :disabled="action.busy.value || readOnly">{{ $t('lab.scenarios.generate') }}</button>
        </div>
      </form>
    </section>
  </AsyncState>
</template>

<script setup>
import { computed, inject, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { parseValues, scenarioStyles } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import InterventionForm from '../../components/lab/InterventionForm.vue'
import Timeline from '../../components/lab/Timeline.vue'

const ctx = inject('experiment')
const { t } = useI18n()
const readOnly = ctx.readOnly
const ticks = computed(() => ctx.experiment.value.config.ticks)

const load = useLoad(async () => {
  const population = ctx.experiment.value.population_id
  const [scenarios, meta, active] = await Promise.all([lab.scenarios(ctx.id), lab.meta(), population ? lab.population(population) : null])
  return { scenarios, meta, groups: (active?.spec.groups ?? []).map((g) => g.name) }
})
const parameters = computed(() => load.data.value.meta.parameters)
const types = computed(() => load.data.value.meta.parameter_types)

const action = useAction()
const reloadAll = async () => {
  // Keep the page mounted: replace the data without going through the loading state
  const scenarios = await lab.scenarios(ctx.id)
  load.data.value = { ...load.data.value, scenarios }
  await ctx.refresh()
}
const act = (fn) => action.run(async () => { await fn(); await reloadAll() })

const describe = (spec) => Object.entries(spec)
  .filter(([key]) => !['type', 'tick'].includes(key))
  .map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : value}`)
  .join(' · ')

const editing = ref(null)
const draft = reactive({ name: '', description: '', parameters: [] })
const startEdit = (s) => {
  editing.value = editing.value === s.id ? null : s.id
  Object.assign(draft, { name: s.name, description: s.description, parameters: Object.entries(s.parameters).map(([key, value]) => ({ key, value })) })
}
const saveEdit = async (s) => {
  const ok = await act(() => lab.updateScenario(s.id, {
    name: draft.name, description: draft.description,
    parameters: Object.fromEntries(draft.parameters.map((row) => [row.key, row.value]))
  }))
  if (ok) editing.value = null
}

const branching = ref(null)
const branchName = ref('')
const startBranch = (s) => {
  branching.value = branching.value === s.id ? null : s.id
  branchName.value = t('lab.scenarios.branchOf', { name: s.name }).slice(0, 120)
}
const branch = async (s) => {
  if (await act(() => lab.branchScenario(s.id, { name: branchName.value }))) branching.value = null
}

const added = reactive({ name: '', description: '', baseline: false })
const create = async () => {
  if (await act(() => lab.createScenario(ctx.id, { ...added }))) Object.assign(added, { name: '', description: '', baseline: false })
}

const sweep = reactive({ rows: [{ key: '', values: '' }], mode: 'one_at_a_time', base: '' })
const runSweep = () => act(async () => {
  const values = {}
  for (const row of sweep.rows) {
    const parsed = parseValues(row.values)
    if (!parsed) throw new Error(t('lab.scenarios.badValues'))
    values[row.key] = parsed
  }
  await lab.sweep(ctx.id, { parameters: values, mode: sweep.mode, ...(sweep.base && { base_scenario_id: sweep.base }) })
  Object.assign(sweep, { rows: [{ key: '', values: '' }] })
})
</script>
