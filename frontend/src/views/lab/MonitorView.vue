<template>
  <Disclaimer />
  <section class="panel" aria-labelledby="h-start">
    <h2 id="h-start">{{ $t('lab.run.start') }}</h2>
    <form @submit.prevent="start">
      <fieldset class="plain grid-fields" :disabled="ctx.readOnly.value">
        <label>{{ $t('lab.run.replicates') }}<input v-model.number="form.replicates" type="number" min="1" :max="limits?.max_replicates" required /></label>
        <label>{{ $t('lab.run.ticks') }}<input v-model.number="form.ticks" type="number" min="1" :max="limits?.max_ticks" required /></label>
        <label>{{ $t('lab.fields.seed') }}<input v-model.number="form.seed" type="number" min="0" required /></label>
        <label>{{ $t('lab.run.policy') }}<select v-model="form.policy"><option value="rule">{{ $t('lab.run.rule') }}</option><option value="llm" :disabled="offline">{{ $t('lab.run.llm') }}</option></select></label>
      </fieldset>
      <p v-if="offline" class="fine">{{ $t('lab.run.llmOffline') }}</p>
      <p v-if="changesDesign" class="fine">{{ $t('lab.run.staleWarning') }}</p>
      <p v-if="starting.error.value" class="error" role="alert">{{ starting.error.value }}</p>
      <button type="submit" class="btn" :disabled="starting.busy.value || ctx.readOnly.value">{{ $t('lab.run.startButton') }}</button>
    </form>
  </section>

  <section class="panel" aria-labelledby="h-runs">
    <h2 id="h-runs">{{ $t('lab.run.runs') }}</h2>
    <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" :empty="load.data.value && !load.data.value.length" :empty-text="$t('lab.run.empty')" @retry="refreshAll">
      <p v-if="pollError" class="error" role="alert">{{ pollError }} <button type="button" class="btn secondary" @click="refreshAll">{{ $t('common.retry') }}</button></p>
      <p role="status" aria-live="polite">{{ $t('lab.run.summary', counts) }}</p>
      <progress :value="counts.done" :max="counts.total" :aria-label="$t('lab.run.overall')"></progress>
      <div class="actions">
        <button type="button" class="btn secondary" :disabled="!load.data.value.some(isActive) || control.busy.value" @click="bulk('pause')">{{ $t('lab.run.pauseAll') }}</button>
        <button type="button" class="btn secondary" :disabled="!load.data.value.some(r => r.status === 'paused') || control.busy.value" @click="bulk('resume')">{{ $t('lab.run.resumeAll') }}</button>
        <button type="button" class="btn secondary" :disabled="!load.data.value.some(r => runActions(r).includes('cancel')) || control.busy.value" @click="bulk('cancel')">{{ $t('lab.run.cancelAll') }}</button>
      </div>
      <p v-if="control.error.value" class="error" role="alert">{{ control.error.value }}</p>
      <ul class="rows runs">
        <li v-for="run in load.data.value" :key="run.id" class="row-item" :class="{ selected: run.id === selected }">
          <div class="grow">
            <p><strong>{{ scenarioName(run.scenario_id) }}</strong> · {{ $t('lab.run.replicate') }} {{ run.replicate + 1 }} · {{ $t('lab.fields.seed') }} {{ run.seed }} <span class="status" :class="`status-${run.status}`">{{ $t(`lab.status.${run.status}`) }}</span><span v-if="run.requested" class="fine"> ({{ $t(`lab.run.requested_${run.requested}`) }})</span></p>
            <progress :value="run.progress.tick" :max="run.progress.total" :aria-label="`${scenarioName(run.scenario_id)} ${run.replicate + 1}`"></progress>
            <p class="fine">{{ $t('lab.chart.tick') }} {{ run.progress.tick }} / {{ run.progress.total }} · <code>{{ run.id }}</code></p>
            <p v-if="run.error" class="error">{{ run.error }}</p>
          </div>
          <div class="actions">
            <button v-for="name in runActions(run)" :key="name" type="button" class="btn secondary" :disabled="control.busy.value" :aria-label="`${$t(`lab.run.${name}`)} ${scenarioName(run.scenario_id)} ${run.replicate + 1}`" @click="controlOne(run, name)">{{ $t(`lab.run.${name}`) }}</button>
            <button type="button" class="btn secondary" :aria-pressed="run.id === selected" :aria-label="`${$t('lab.run.events')} ${scenarioName(run.scenario_id)} ${run.replicate + 1}`" @click="select(run.id)">{{ $t('lab.run.events') }}</button>
          </div>
        </li>
      </ul>
    </AsyncState>
  </section>

  <section v-if="selected" class="panel" aria-labelledby="h-feed">
    <div class="panel-head">
      <h2 id="h-feed">{{ $t('lab.run.feed') }} <code>{{ selected }}</code></h2>
      <label class="check"><input v-model="quiet" type="checkbox" />{{ $t('lab.run.hideRoutine') }}</label>
    </div>
    <p class="fine">{{ $t('lab.run.feedHelp', { n: received }) }}</p>
    <p v-if="!visible.length" class="fine">{{ $t('lab.run.noEvents') }}</p>
    <ol class="feed" tabindex="0" :aria-label="$t('lab.run.feed')">
      <li v-for="event in visible" :key="event.key"><span class="fine">{{ event.tick }}</span> <strong>{{ event.kind }}</strong> <code>{{ JSON.stringify(event.payload) }}</code></li>
    </ol>
  </section>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, reactive, ref, shallowRef } from 'vue'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { createPollGuard, createPoller } from '../../utils/pollGuard'
import { isActive, runActions } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'

const FEED = 200
const ROUTINE = ['tick_start', 'tick_end', 'post_seen', 'agent_act', 'opinion_changed', 'checkpoint']

const ctx = inject('experiment')
const e = ctx.experiment.value
const form = reactive({ replicates: e.replicates, ticks: e.config.ticks, seed: e.base_seed, policy: 'rule' })
const changesDesign = computed(() => {
  const x = ctx.experiment.value
  return x.counts.runs > 0 && (form.ticks !== x.config.ticks || form.seed !== x.base_seed)
})

// If this cannot be read the server still refuses model runs without a provider
const offline = ref(false)
lab.providers().then((p) => { offline.value = p.active === 'offline' }).catch(() => {})

const scenarios = shallowRef([])
const limits = shallowRef(null)
const load = useLoad(async () => {
  const [list, runs, meta] = await Promise.all([lab.scenarios(ctx.id), lab.runs(ctx.id), lab.meta()])
  scenarios.value = list
  limits.value = meta.limits
  return sortRuns(runs)
})
const sortRuns = (runs) => [...runs].sort((a, b) => b.created_at.localeCompare(a.created_at))
const scenarioName = (id) => scenarios.value.find((s) => s.id === id)?.name ?? id

const counts = computed(() => {
  const runs = load.data.value ?? []
  const of = (...s) => runs.filter((r) => s.includes(r.status)).length
  return {
    total: runs.length, done: of('completed', 'failed', 'cancelled'), completed: of('completed'),
    active: of('queued', 'running'), paused: of('paused'), failed: of('failed', 'cancelled')
  }
})

// Event feed: cursor polling of the selected run
const selected = ref(null)
const events = shallowRef([])
const received = ref(0)
const quiet = ref(true)
let cursor = 0
let serial = 0
let more = false
const visible = computed(() => (quiet.value ? events.value.filter((ev) => !ROUTINE.includes(ev.kind)) : events.value).slice(-FEED).reverse())
const fetchEvents = async () => {
  const id = selected.value
  if (!id) return
  const page = await lab.events(id, cursor)
  if (id !== selected.value) return
  if (page.reset) { events.value = []; received.value = 0 }
  cursor = page.next_cursor
  more = page.events.length >= 2000
  received.value += page.events.length
  if (page.events.length || page.reset) {
    const added = page.events.map((ev) => ({ ...ev, key: ++serial }))
    // Keep the rare events (interventions, run state) even when routine ones flood the log
    const all = [...events.value, ...added]
    const routine = all.filter((ev) => ROUTINE.includes(ev.kind)).slice(-FEED)
    events.value = [...all.filter((ev) => !ROUTINE.includes(ev.kind)).slice(-FEED), ...routine].sort((a, b) => a.key - b.key)
  }
}
const drain = async () => {
  do { await fetchEvents() } while (more && selected.value)
}
const select = async (id) => {
  if (selected.value === id) return
  selected.value = id
  events.value = []
  received.value = 0
  cursor = 0
  try { await drain() } catch (error) { pollError.value = error.message }
}

// Poll while anything is queued or running
const pollError = ref('')
let poller = null
const stop = () => { poller?.stop(); poller = null }
const watchRuns = () => {
  if (poller || !(load.data.value ?? []).some(isActive)) return
  const guard = createPollGuard()
  poller = createPoller(async () => {
    try {
      load.data.value = sortRuns(await lab.runs(ctx.id))
      await drain()
      guard.ok()
      pollError.value = ''
    } catch (error) {
      pollError.value = error.message
      if (guard.failed(error)) stop()
      return false
    }
    if (!load.data.value.some(isActive)) {
      stop()
      await ctx.refresh()
    }
  }, 1000)
}
const refreshAll = async () => {
  pollError.value = ''
  stop()
  await load.reload()
  if (!selected.value && load.data.value?.length) await select((load.data.value.find(isActive) ?? load.data.value[0]).id)
  watchRuns()
}
onBeforeUnmount(() => { stop(); selected.value = null })
load.reload().then(async () => {
  if (load.data.value?.length) await select((load.data.value.find(isActive) ?? load.data.value[0]).id)
  watchRuns()
})

const update = async () => {
  load.data.value = sortRuns(await lab.runs(ctx.id))
  await ctx.refresh()
  watchRuns()
}
const starting = useAction()
const start = () => starting.run(async () => {
  const x = ctx.experiment.value
  const changes = {}
  if (form.ticks !== x.config.ticks) changes.config = { ticks: form.ticks }
  if (form.seed !== x.base_seed) changes.base_seed = form.seed
  if (form.replicates !== x.replicates) changes.replicates = form.replicates
  if (Object.keys(changes).length) {
    await lab.updateExperiment(ctx.id, changes)
    await ctx.refresh()
  }
  const { runs } = await lab.startRuns(ctx.id, { replicates: form.replicates, agent_policy: form.policy })
  await update()
  await select(runs[0].id)
})

const control = useAction()
const controlOne = (run, name) => control.run(async () => {
  try { await lab.controlRun(run.id, name) } finally { await update() }
})
const bulk = (name) => control.run(async () => {
  const targets = load.data.value.filter((r) => runActions(r).includes(name))
  const results = await Promise.allSettled(targets.map((r) => lab.controlRun(r.id, name)))
  await update()
  const failed = results.find((r) => r.status === 'rejected')
  if (failed) throw failed.reason
})
</script>
