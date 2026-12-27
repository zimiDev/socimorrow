<template>
  <AsyncState :loading="loading" :error="error" :ready="!!data" @retry="reload">
    <div class="page-head">
      <p class="eyebrow"><span class="status" :class="`status-${data.status}`">{{ $t(`lab.status.${data.status}`) }}</span> <code>{{ data.id }}</code></p>
      <h1>{{ data.title }}</h1>
    </div>
    <nav ref="tabsBar" class="tabs" :aria-label="$t('lab.nav.experiment')">
      <router-link v-for="tab in tabs" :key="tab" :to="{ name: `lab-${tab}`, params: { id } }">{{ $t(`lab.tabs.${tab}`) }}</router-link>
    </nav>
    <div v-if="data.status === 'archived'" class="notice">
      <p>{{ $t('lab.archivedNotice') }}</p>
      <button type="button" class="btn" :disabled="action.busy.value" @click="resume">{{ $t('lab.actions.resume') }}</button>
    </div>
    <p v-if="action.error.value" class="error" role="alert">{{ action.error.value }}</p>
    <router-view :key="$route.name" />
  </AsyncState>
</template>

<script setup>
import { computed, nextTick, provide, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import lab from '../../api/lab'
import { useAction, useLoad } from '../../utils/useLoad'
import AsyncState from '../../components/lab/AsyncState.vue'

const tabs = ['builder', 'population', 'scenarios', 'run', 'compare', 'dynamics', 'risk', 'tournament', 'report']
const route = useRoute()
const id = route.params.id
const { data, error, loading, reload } = useLoad(() => lab.experiment(id))
const action = useAction()
// On narrow screens the tab bar scrolls: keep the current tab visible
const tabsBar = ref(null)
watch(() => [route.name, !!data.value], async () => {
  await nextTick()
  tabsBar.value?.querySelector('.router-link-exact-active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}, { immediate: true })
// Silent refresh: the page stays mounted while the header updates
const refresh = async () => {
  try { data.value = await lab.experiment(id) } catch (e) { console.warn('Refresh failed:', e.message) }
}
const resume = () => action.run(async () => { await lab.resumeExperiment(id); await refresh() })
provide('experiment', { id, experiment: data, refresh, readOnly: computed(() => data.value?.status === 'archived') })
</script>
