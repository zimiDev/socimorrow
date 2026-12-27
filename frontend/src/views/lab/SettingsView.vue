<template>
  <div class="page-head">
    <h1>{{ $t('lab.settings.title') }}</h1>
    <p class="lede">{{ $t('lab.settings.lede') }}</p>
  </div>
  <section class="panel" aria-labelledby="h-conf">
    <h2 id="h-conf">{{ $t('lab.settings.configure') }}</h2>
    <p>{{ $t('lab.settings.env') }}</p>
    <p><code>SOCIMORROW_PROVIDER</code> · <code>docs/providers.md</code></p>
    <p class="fine">{{ $t('lab.settings.noKeys') }}</p>
  </section>
  <section class="panel" aria-labelledby="h-prov">
    <h2 id="h-prov">{{ $t('lab.settings.providers') }}</h2>
    <AsyncState :loading="load.loading.value" :error="load.error.value" :ready="!!load.data.value" @retry="load.reload">
      <ul class="cards">
        <li v-for="p in load.data.value.providers" :key="p.provider" class="card">
          <h3>{{ p.provider }} <span v-if="p.provider === load.data.value.active" class="badge">{{ $t('lab.settings.active') }}</span></h3>
          <p class="status" :class="p.configured ? 'status-completed' : 'status-draft'">{{ p.configured ? $t('lab.settings.configured') : $t('lab.settings.notConfigured') }}</p>
          <p v-if="p.message" class="fine">{{ p.message }}</p>
          <p v-if="p.model" class="fine break">{{ $t('lab.settings.model') }}: {{ p.model }}</p>
          <p v-if="p.base_url_host" class="fine break">{{ $t('lab.settings.host') }}: {{ p.base_url_host }}</p>
          <p v-if="p.capabilities" class="chips">
            <span v-for="(value, key) in p.capabilities" :key="key" class="chip">{{ key }}: {{ typeof value === 'boolean' ? (value ? $t('lab.yes') : $t('lab.no')) : value ?? '—' }}</span>
          </p>
          <button type="button" class="btn secondary" :disabled="testing === p.provider" :aria-label="`${$t('lab.settings.test')}: ${p.provider}`" @click="test(p.provider)">{{ testing === p.provider ? $t('lab.settings.testing') : $t('lab.settings.test') }}</button>
          <p v-if="results[p.provider]" role="status" :class="results[p.provider].ok ? 'ok' : 'error'">
            {{ results[p.provider].ok ? $t('lab.settings.ok', { seconds: formatNumber(results[p.provider].latency_s, 3) }) : $t('lab.settings.failed', { message: results[p.provider].message || results[p.provider].error }) }}
          </p>
        </li>
      </ul>
    </AsyncState>
  </section>
  <section class="panel" aria-labelledby="h-legacy">
    <h2 id="h-legacy">{{ $t('lab.settings.legacyTitle') }}</h2>
    <p class="fine">{{ $t('lab.settings.legacyHelp') }}</p>
    <router-link to="/legacy" class="btn secondary">{{ $t('lab.settings.legacyLink') }}</router-link>
  </section>
</template>

<script setup>
import { reactive, ref } from 'vue'
import lab from '../../api/lab'
import { useLoad } from '../../utils/useLoad'
import { formatNumber } from '../../utils/labData'
import AsyncState from '../../components/lab/AsyncState.vue'

const load = useLoad(() => lab.providers())
const testing = ref(null)
const results = reactive({})
const test = async (provider) => {
  testing.value = provider
  delete results[provider]
  try { results[provider] = await lab.testProvider(provider) } catch (error) { results[provider] = { ok: false, message: error.message } }
  testing.value = null
}
</script>
