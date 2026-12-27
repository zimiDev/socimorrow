<template>
  <div class="page-head">
    <p class="eyebrow">{{ $t('lab.dashboard.eyebrow') }}</p>
    <h1>{{ $t('lab.dashboard.title') }}</h1>
    <p class="lede">{{ $t('lab.dashboard.lede') }}</p>
  </div>

  <section class="panel" aria-labelledby="h-new">
    <h2 id="h-new">{{ $t('lab.dashboard.create') }}</h2>
    <AsyncState :loading="templates.loading.value" :error="templates.error.value" :ready="!!templates.data.value" @retry="templates.reload">
      <form @submit.prevent="create">
        <fieldset class="choices">
          <legend>{{ $t('lab.dashboard.startFrom') }}</legend>
          <label v-for="t in [{ key: '', title: $t('lab.dashboard.blank') }, ...templates.data.value]" :key="t.key" class="choice" :class="{ on: form.template === t.key }">
            <input v-model="form.template" type="radio" name="template" :value="t.key" />
            <strong>{{ t.title }}</strong>
            <span class="fine">{{ t.research_question || $t('lab.dashboard.blankHelp') }}</span>
          </label>
        </fieldset>
        <div class="fields">
          <label>{{ $t('lab.fields.title') }}<input v-model="form.title" maxlength="200" :required="!form.template" :placeholder="form.template ? $t('lab.dashboard.fromTemplate') : ''" /></label>
          <template v-if="!form.template">
            <label>{{ $t('lab.fields.question') }}<textarea v-model="form.research_question" rows="2" maxlength="2000" required></textarea></label>
            <label>{{ $t('lab.fields.objective') }}<textarea v-model="form.decision_objective" rows="2" maxlength="2000" required></textarea></label>
          </template>
        </div>
        <p v-if="creating.error.value" class="error" role="alert">{{ creating.error.value }}</p>
        <button type="submit" class="btn" :disabled="creating.busy.value">{{ $t('lab.actions.create') }}</button>
      </form>
    </AsyncState>
  </section>

  <section class="panel" aria-labelledby="h-list">
    <div class="panel-head">
      <h2 id="h-list">{{ $t('lab.dashboard.list') }}</h2>
      <label class="inline">{{ $t('lab.fields.status') }}
        <select v-model="filter" @change="page(0)">
          <option value="">{{ $t('lab.dashboard.all') }}</option>
          <option v-for="s in statuses" :key="s" :value="s">{{ $t(`lab.status.${s}`) }}</option>
        </select>
      </label>
    </div>
    <p v-if="action.error.value" class="error" role="alert">{{ action.error.value }}</p>
    <AsyncState :loading="list.loading.value" :error="list.error.value" :ready="!!list.data.value" :empty="list.data.value?.total === 0" :empty-text="$t('lab.dashboard.empty')" @retry="list.reload">
      <ul class="cards">
        <li v-for="e in list.data.value.items" :key="e.id" class="card">
          <p><span class="status" :class="`status-${e.status}`">{{ $t(`lab.status.${e.status}`) }}</span></p>
          <h3><router-link :to="{ name: 'lab-builder', params: { id: e.id } }">{{ e.title }}</router-link></h3>
          <p class="fine clamp">{{ e.research_question }}</p>
          <p class="fine">{{ $t('lab.dashboard.updated') }} <time :datetime="e.updated_at">{{ new Date(e.updated_at).toLocaleString() }}</time></p>
          <p class="counts">
            <span><strong>{{ e.counts.runs }}</strong> {{ $t('lab.dashboard.runs') }}</span>
            <span><strong>{{ e.counts.scenarios }}</strong> {{ $t('lab.dashboard.scenarios') }}</span>
            <span><strong>{{ e.counts.reports }}</strong> {{ $t('lab.dashboard.reports') }}</span>
          </p>
          <div class="actions">
            <router-link class="btn" :to="{ name: 'lab-builder', params: { id: e.id } }">{{ $t('lab.actions.open') }}</router-link>
            <button type="button" class="btn secondary" :disabled="action.busy.value" :aria-label="`${$t('lab.actions.clone')}: ${e.title}`" @click="act(() => lab.cloneExperiment(e.id, {}))">{{ $t('lab.actions.clone') }}</button>
            <button v-if="e.status === 'archived'" type="button" class="btn secondary" :disabled="action.busy.value" :aria-label="`${$t('lab.actions.resume')}: ${e.title}`" @click="act(() => lab.resumeExperiment(e.id))">{{ $t('lab.actions.resume') }}</button>
            <button v-else type="button" class="btn secondary" :disabled="action.busy.value" :aria-label="`${$t('lab.actions.archive')}: ${e.title}`" @click="act(() => lab.archiveExperiment(e.id))">{{ $t('lab.actions.archive') }}</button>
          </div>
        </li>
      </ul>
      <div v-if="list.data.value.total > SIZE" class="actions">
        <button type="button" class="btn secondary" :disabled="offset === 0" @click="page(offset - SIZE)">{{ $t('common.back') }}</button>
        <span class="fine">{{ offset + 1 }}–{{ offset + list.data.value.items.length }} / {{ list.data.value.total }}</span>
        <button type="button" class="btn secondary" :disabled="offset + SIZE >= list.data.value.total" @click="page(offset + SIZE)">{{ $t('common.next') }}</button>
      </div>
    </AsyncState>
  </section>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import AsyncState from '../../components/lab/AsyncState.vue'

const SIZE = 24
const statuses = ['draft', 'ready', 'running', 'completed', 'archived']
const router = useRouter()
const { t } = useI18n()
const filter = ref('')
const offset = ref(0)
const list = useLoad(async () => {
  const result = await lab.experiments({ offset: offset.value, limit: SIZE, ...(filter.value && { status: filter.value }) })
  // The list has no counts; each experiment does
  const items = await Promise.all(result.items.map((e) => lab.experiment(e.id)))
  items.sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  return { ...result, items }
})
const templates = useLoad(() => lab.templates())
const page = (next) => { offset.value = Math.max(0, next); list.reload() }

const action = useAction()
const act = (fn) => action.run(async () => { await fn(); await list.reload() })

const form = reactive({ template: '', title: '', research_question: '', decision_objective: '' })
const creating = useAction()
const create = () => creating.run(async () => {
  const workspaces = await lab.workspaces()
  const workspace = workspaces[0] ?? await lab.createWorkspace({ name: t('lab.dashboard.workspace') })
  const body = { workspace_id: workspace.id }
  if (form.template) body.template = form.template
  for (const key of form.template ? ['title'] : ['title', 'research_question', 'decision_objective']) {
    if (form[key].trim()) body[key] = form[key].trim()
  }
  const experiment = await lab.createExperiment(body)
  router.push({ name: 'lab-builder', params: { id: experiment.id } })
})
</script>
