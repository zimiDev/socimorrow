<template>
  <Disclaimer />
  <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
    <section class="panel" aria-labelledby="h-obj">
      <h2 id="h-obj">{{ $t('lab.tournament.objectives') }}</h2>
      <form @submit.prevent="run">
        <fieldset class="plain" :disabled="ctx.readOnly.value">
          <div v-for="(o, i) in objectives" :key="o.uid" class="grid-fields box">
            <label>{{ $t('lab.fields.metric') }}<select v-model="o.metric" required><option v-for="m in load.data.value.metrics" :key="m" :value="m">{{ m }}</option></select></label>
            <label>{{ $t('lab.fields.direction') }}<select v-model="o.direction"><option value="maximize">{{ $t('lab.direction.maximize') }}</option><option value="minimize">{{ $t('lab.direction.minimize') }}</option></select></label>
            <label>{{ $t('lab.tournament.weight') }}<input v-model.number="o.weight" type="number" min="0.000001" max="1000" step="any" required /></label>
            <label>{{ $t('lab.tournament.constraint') }}<input v-model="o.threshold" type="number" step="any" :placeholder="o.direction === 'maximize' ? $t('lab.tournament.atLeast') : $t('lab.tournament.atMost')" /></label>
            <button type="button" class="btn secondary" :disabled="objectives.length === 1" @click="objectives.splice(i, 1)">{{ $t('lab.actions.delete') }}</button>
          </div>
          <div class="grid-fields">
            <label>{{ $t('lab.tournament.bootstrap') }}<input v-model.number="bootstrap" type="number" min="100" max="5000" required /></label>
          </div>
        </fieldset>
        <p v-if="running.error.value" class="error" role="alert">{{ running.error.value }}</p>
        <div class="actions">
          <button type="button" class="btn secondary" :disabled="ctx.readOnly.value || objectives.length >= 10" @click="add">{{ $t('lab.tournament.addObjective') }}</button>
          <button type="submit" class="btn" :disabled="running.busy.value || ctx.readOnly.value">{{ $t('lab.tournament.run') }}</button>
        </div>
      </form>
    </section>

    <p v-if="!current" class="state">{{ $t('lab.tournament.empty') }}</p>
    <template v-else>
      <p v-if="stale" class="notice" role="status">{{ $t('lab.tournament.stale') }}</p>
      <section class="panel" aria-labelledby="h-rank">
        <div class="panel-head">
          <h2 id="h-rank">{{ $t('lab.tournament.ranking') }} <KindTag kind="estimate" /></h2>
          <div class="actions">
            <label v-if="load.data.value.list.length > 1" class="inline">{{ $t('lab.tournament.history') }}<select :value="current.id" @change="open($event.target.value)"><option v-for="x in load.data.value.list" :key="x.id" :value="x.id">{{ new Date(x.created_at).toLocaleString() }}</option></select></label>
            <button type="button" class="btn secondary" @click="csv">{{ $t('lab.actions.csv') }}</button>
          </div>
        </div>
        <p class="fine">{{ $t('lab.tournament.meta', { replicates: result.replicates, iterations: result.bootstrap.iterations }) }} {{ result.methods_agree ? $t('lab.tournament.agree') : $t('lab.tournament.disagree') }}</p>
        <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.tournament.ranking')">
          <table class="ranking">
            <thead><tr><th>{{ $t('lab.tournament.rank') }}</th><th>{{ $t('lab.fields.scenario') }}</th><th>{{ $t('lab.tournament.weightedSum') }}</th><th>TOPSIS</th><th>{{ $t('lab.tournament.pFirst') }}</th><th>{{ $t('lab.tournament.stability') }}</th><th>{{ $t('lab.tournament.feasible') }}</th></tr></thead>
            <tbody>
              <tr v-for="s in result.strategies" :key="s.scenario_id">
                <td>{{ s.rank }}</td><th>{{ s.name }}</th><td>{{ formatNumber(s.weighted_sum) }}</td><td>{{ formatNumber(s.topsis) }} (#{{ s.topsis_rank }})</td><td>{{ formatPercent(s.p_first) }}</td>
                <td><span class="stack" role="img" :aria-label="rankText(s)"><i v-for="(p, r) in s.rank_probability" :key="r" :style="{ width: `${p * 100}%`, opacity: 1 - r / s.rank_probability.length }" :title="`#${r + 1}: ${formatPercent(p)}`"></i></span></td>
                <td>{{ s.feasible ? $t('lab.yes') : `${$t('lab.no')}: ${s.violated.join(', ')}` }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <h3>{{ $t('lab.tournament.recommendation') }}</h3>
        <ul class="list"><li v-for="(r, i) in result.recommendation" :key="i">{{ r.text }} <Evidence :ids="r.evidence" /></li></ul>
      </section>

      <section class="panel" aria-labelledby="h-trade">
        <h2 id="h-trade">{{ $t('lab.tournament.tradeoffs') }}</h2>
        <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.tournament.means')">
          <table>
            <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th v-for="o in result.objectives" :key="o.metric">{{ o.metric }} ({{ $t(`lab.direction.${o.direction}`) }})</th></tr></thead>
            <tbody><tr v-for="s in result.strategies" :key="s.scenario_id"><th>{{ s.name }}</th><td v-for="o in result.objectives" :key="o.metric">{{ formatNumber(s.means[o.metric].mean) }} <span class="fine">{{ formatCi(s.means[o.metric].ci95) }}</span></td></tr></tbody>
          </table>
        </div>
        <h3>{{ $t('lab.tournament.dominance') }}</h3>
        <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.tournament.dominance')">
          <table>
            <thead><tr><th></th><th v-for="s in result.strategies" :key="s.scenario_id">{{ s.name }}</th></tr></thead>
            <tbody><tr v-for="a in result.strategies" :key="a.scenario_id"><th>{{ a.name }}</th><td v-for="b in result.strategies" :key="b.scenario_id" :class="matrix[a.scenario_id]?.[b.scenario_id]">{{ a === b ? '—' : $t(`lab.tournament.relation_${matrix[a.scenario_id][b.scenario_id]}`) }}</td></tr></tbody>
          </table>
        </div>
      </section>

      <section class="panel" aria-labelledby="h-risk">
        <h2 id="h-risk">{{ $t('lab.tournament.risk') }} <KindTag kind="estimate" /></h2>
        <p class="fine">{{ $t('lab.tournament.riskHelp') }}</p>
        <div class="table-scroll" tabindex="0" role="region" :aria-label="$t('lab.tournament.risk')">
          <table>
            <thead><tr><th>{{ $t('lab.fields.scenario') }}</th><th>{{ $t('lab.fields.metric') }}</th><th>{{ $t('lab.tournament.worst') }}</th><th>{{ $t('lab.tournament.cvar') }}</th><th>{{ $t('lab.fields.evidence') }}</th></tr></thead>
            <tbody>
              <template v-for="s in result.strategies" :key="s.scenario_id">
                <tr v-for="(r, metric) in s.risk.objectives" :key="`${s.scenario_id}-${metric}`"><th>{{ s.name }}</th><td>{{ metric }}</td><td>{{ formatNumber(r.worst) }}</td><td>{{ formatNumber(r.cvar) }}</td><td class="wrap"><Evidence :ids="r.evidence" /></td></tr>
                <tr><th>{{ s.name }}</th><td>{{ $t('lab.tournament.score') }}</td><td>{{ formatNumber(s.risk.worst_replicate_score) }}</td><td>{{ formatNumber(s.risk.cvar_score) }}</td><td></td></tr>
              </template>
            </tbody>
          </table>
        </div>
      </section>

      <section class="panel" aria-labelledby="h-counter">
        <h2 id="h-counter">{{ $t('lab.tournament.counter') }}</h2>
        <p v-if="!result.counterarguments.length" class="fine">{{ $t('lab.tournament.noCounter') }}</p>
        <ul class="list counter"><li v-for="(c, i) in result.counterarguments" :key="i">{{ c.text }} <Evidence :ids="c.evidence" /></li></ul>
      </section>
    </template>
  </AsyncState>
</template>

<script setup>
import { computed, inject, ref, shallowRef } from 'vue'
import lab, { saveBlob } from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import { dominanceMatrix, formatCi, formatNumber, formatPercent, isStale } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'
import Disclaimer from '../../components/lab/Disclaimer.vue'
import Evidence from '../../components/lab/Evidence.vue'
import KindTag from '../../components/lab/KindTag.vue'

const ctx = inject('experiment')
let uid = 0
const row = (o = {}) => ({ uid: ++uid, metric: o.metric ?? 'mean_opinion', direction: o.direction ?? 'maximize', weight: o.weight ?? 1, threshold: o.threshold ?? '' })
const objectives = ref((ctx.experiment.value.objectives.length ? ctx.experiment.value.objectives : [undefined]).map(row))
const bootstrap = ref(1000)
const current = shallowRef(null)
const comparison = shallowRef(null)

const load = useLoad(async () => {
  const [meta, list] = await Promise.all([lab.meta(), lab.tournaments(ctx.id)])
  list.sort((a, b) => b.created_at.localeCompare(a.created_at))
  current.value = list.length ? await lab.tournament(list[0].id) : null
  // Only used to flag outdated tournaments; 409 means there are no current results
  comparison.value = list.length ? await lab.compare(ctx.id).catch((e) => e.response?.status === 409 ? { scenarios: [] } : null) : null
  return { list, metrics: Object.keys(meta.metrics).filter((m) => m !== 'time_to_consensus') }
})
const result = computed(() => current.value.result)
const stale = computed(() => !!comparison.value && isStale(current.value, comparison.value))
const matrix = computed(() => dominanceMatrix(result.value.trade_offs))
const rankText = (s) => s.rank_probability.map((p, r) => `#${r + 1} ${formatPercent(p)}`).join(', ')

const add = () => objectives.value.push(row({ metric: load.data.value.metrics.find((m) => !objectives.value.some((o) => o.metric === m)) }))
const open = async (id) => { current.value = await lab.tournament(id) }
const running = useAction()
const run = () => running.run(async () => {
  const body = {
    objectives: objectives.value.map(({ metric, direction, weight, threshold }) => ({ metric, direction, weight, ...(threshold !== '' && { threshold: Number(threshold) }) })),
    bootstrap: bootstrap.value
  }
  const created = await lab.createTournament(ctx.id, body)
  load.data.value = { ...load.data.value, list: [created, ...load.data.value.list] }
  current.value = created
  comparison.value = null
  await ctx.refresh()
})
const csv = () => running.run(async () => saveBlob(await lab.tournamentCsv(current.value.id), `${current.value.id}.csv`))
</script>
