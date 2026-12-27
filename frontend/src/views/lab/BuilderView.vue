<template>
  <section class="panel" aria-labelledby="h-design">
    <h2 id="h-design">{{ $t('lab.builder.design') }}</h2>
    <form @submit.prevent="save">
      <fieldset :disabled="ctx.readOnly.value" class="plain fields">
        <label>{{ $t('lab.fields.title') }}<input v-model="form.title" required maxlength="200" /></label>
        <label>{{ $t('lab.fields.question') }}<textarea v-model="form.research_question" rows="2" required maxlength="2000"></textarea></label>
        <label>{{ $t('lab.fields.objective') }}<textarea v-model="form.decision_objective" rows="2" required maxlength="2000"></textarea></label>
        <label>{{ $t('lab.fields.topic') }}<input v-model="form.topic" required maxlength="200" /></label>
      </fieldset>
      <p v-if="saving.error.value" class="error" role="alert">{{ saving.error.value }}</p>
      <div class="actions">
        <button type="submit" class="btn" :disabled="saving.busy.value || ctx.readOnly.value">{{ $t('lab.actions.save') }}</button>
        <span v-if="saved" class="fine" role="status">{{ $t('lab.saved') }}</span>
      </div>
    </form>
  </section>

  <section class="panel" aria-labelledby="h-steps">
    <h2 id="h-steps">{{ $t('lab.builder.steps') }}</h2>
    <ol class="steps">
      <li v-for="(step, i) in steps" :key="step.route">
        <router-link :to="{ name: step.route, params: { id: ctx.id } }"><span class="step-num">{{ String(i + 1).padStart(2, '0') }}</span>{{ step.title }}</router-link>
        <span class="fine">{{ step.detail }}</span>
      </li>
    </ol>
  </section>

  <section class="panel" aria-labelledby="h-hyp">
    <h2 id="h-hyp">{{ $t('lab.builder.hypotheses') }}</h2>
    <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
      <p v-if="!load.data.value.hypotheses.length" class="fine">{{ $t('lab.builder.noHypotheses') }}</p>
      <ul class="rows">
        <li v-for="h in load.data.value.hypotheses" :key="h.id" class="row-item">
          <div>
            <p>{{ h.statement }}</p>
            <p class="fine"><code>{{ h.metric }}</code> · {{ $t(`lab.direction.${h.direction}`) }} · {{ scenarioName(h.scenario_id) }} · {{ $t('lab.builder.minEffect') }} {{ h.min_effect }}</p>
          </div>
          <div class="actions">
            <button type="button" class="btn secondary" :disabled="ctx.readOnly.value" :aria-label="`${$t('lab.actions.edit')}: ${h.statement}`" @click="edit(h)">{{ $t('lab.actions.edit') }}</button>
            <button type="button" class="btn secondary" :disabled="ctx.readOnly.value || action.busy.value" :aria-label="`${$t('lab.actions.delete')}: ${h.statement}`" @click="remove(h)">{{ $t('lab.actions.delete') }}</button>
          </div>
        </li>
      </ul>
      <form ref="hypForm" @submit.prevent="submit">
        <h3>{{ draft.id ? $t('lab.builder.editHypothesis') : $t('lab.builder.addHypothesis') }}</h3>
        <fieldset :disabled="ctx.readOnly.value" class="plain grid-fields">
          <label class="wide">{{ $t('lab.fields.statement') }}<input v-model="draft.statement" required maxlength="1000" /></label>
          <label>{{ $t('lab.fields.metric') }}<select v-model="draft.metric" required><option v-for="m in load.data.value.metrics" :key="m" :value="m">{{ m }}</option></select></label>
          <label>{{ $t('lab.fields.direction') }}<select v-model="draft.direction"><option value="increase">{{ $t('lab.direction.increase') }}</option><option value="decrease">{{ $t('lab.direction.decrease') }}</option></select></label>
          <label>{{ $t('lab.fields.scenario') }}<select v-model="draft.scenario_id"><option value="">{{ $t('lab.builder.anyScenario') }}</option><option v-for="s in load.data.value.scenarios.filter(s => !s.baseline)" :key="s.id" :value="s.id">{{ s.name }}</option></select></label>
          <label>{{ $t('lab.builder.minEffect') }}<input v-model.number="draft.min_effect" type="number" min="0" step="any" /></label>
        </fieldset>
        <p v-if="action.error.value" class="error" role="alert">{{ action.error.value }}</p>
        <div class="actions">
          <button type="submit" class="btn" :disabled="action.busy.value || ctx.readOnly.value">{{ draft.id ? $t('lab.actions.save') : $t('lab.actions.add') }}</button>
          <button v-if="draft.id" type="button" class="btn secondary" @click="reset">{{ $t('common.cancel') }}</button>
        </div>
      </form>
    </AsyncState>
  </section>
</template>

<script setup>
import { computed, inject, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import AsyncState from '../../components/lab/AsyncState.vue'

const ctx = inject('experiment')
const { t } = useI18n()

const e = ctx.experiment.value
const form = reactive({ title: e.title, research_question: e.research_question, decision_objective: e.decision_objective, topic: e.config.topic })
const saving = useAction()
const saved = ref(false)
watch(form, () => { saved.value = false })
const save = async () => {
  const ok = await saving.run(async () => {
    const { topic, ...fields } = form
    const body = { ...fields }
    // Changing the configuration makes earlier runs stale; only send it if edited
    if (topic !== ctx.experiment.value.config.topic) body.config = { topic }
    await lab.updateExperiment(ctx.id, body)
    await ctx.refresh()
  })
  saved.value = ok
}

const load = useLoad(async () => {
  const [hypotheses, scenarios, meta] = await Promise.all([lab.hypotheses(ctx.id), lab.scenarios(ctx.id), lab.meta()])
  const metrics = Object.keys(meta.metrics).filter((m) => m !== 'time_to_consensus')
  return { hypotheses, scenarios, metrics }
})
const scenarioName = (id) => load.data.value.scenarios.find((s) => s.id === id)?.name ?? t('lab.builder.anyScenario')

const steps = computed(() => {
  const x = ctx.experiment.value
  return [
    { route: 'lab-population', title: t('lab.tabs.population'), detail: x.population_id ? t('lab.builder.populationSet') : t('lab.builder.populationMissing') },
    { route: 'lab-scenarios', title: t('lab.tabs.scenarios'), detail: t('lab.builder.scenarioCount', { n: x.counts.scenarios }) },
    { route: 'lab-run', title: t('lab.tabs.run'), detail: t('lab.builder.runCount', { n: x.counts.runs }) },
    { route: 'lab-tournament', title: t('lab.tabs.tournament'), detail: t('lab.builder.tournamentCount', { n: x.counts.tournaments }) },
    { route: 'lab-report', title: t('lab.tabs.report'), detail: t('lab.builder.reportCount', { n: x.counts.reports }) }
  ]
})

const blank = { id: null, statement: '', metric: 'mean_opinion', direction: 'increase', scenario_id: '', min_effect: 0 }
const draft = reactive({ ...blank })
const hypForm = ref(null)
const reset = () => Object.assign(draft, blank)
const edit = (h) => {
  Object.assign(draft, { id: h.id, statement: h.statement, metric: h.metric, direction: h.direction, scenario_id: h.scenario_id ?? '', min_effect: h.min_effect })
  hypForm.value.querySelector('input').focus()
}
const action = useAction()
const after = async () => { await load.reload(); await ctx.refresh() }
const submit = () => action.run(async () => {
  const { id, ...body } = draft
  body.scenario_id = body.scenario_id || null
  body.min_effect = Number(body.min_effect) || 0
  await (id ? lab.updateHypothesis(id, body) : lab.createHypothesis(ctx.id, body))
  reset()
  await after()
})
const remove = (h) => action.run(async () => { await lab.deleteHypothesis(h.id); if (draft.id === h.id) reset(); await after() })
</script>
