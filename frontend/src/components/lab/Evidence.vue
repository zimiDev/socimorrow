<template>
  <span v-if="ids?.length" class="evidence">
    <button v-for="id in shown" :key="id" type="button" class="chip" :aria-label="$t('lab.evidence.open', { id })" @click="open(id)">{{ id }}</button>
    <button v-if="ids.length > limit" type="button" class="chip more" :aria-expanded="expanded" @click="expanded = !expanded">
      {{ expanded ? $t('common.showLess') : $t('lab.evidence.more', { n: ids.length - limit }) }}
    </button>
    <dialog ref="dialog" class="dialog" :aria-label="$t('lab.evidence.title')" @close="selected = null">
      <template v-if="selected">
        <h3>{{ $t('lab.evidence.title') }} <code>{{ selected }}</code></h3>
        <AsyncState :loading="loading" :error="error" :ready="!!data" @retry="reload">
          <p class="fine">{{ $t('lab.evidence.type') }}: <strong>{{ data.type }}</strong> <KindTag :kind="data.record.kind && ['observed', 'heuristic', 'estimate'].includes(data.record.kind) ? data.record.kind : ''" /></p>
          <pre tabindex="0">{{ JSON.stringify(data.record, null, 2) }}</pre>
        </AsyncState>
      </template>
      <form method="dialog"><button class="btn secondary">{{ $t('common.close') }}</button></form>
    </dialog>
  </span>
  <span v-else class="fine">{{ $t('lab.evidence.none') }}</span>
</template>

<script setup>
import { computed, ref } from 'vue'
import lab from '../../api/lab'
import { useLoad } from '../../utils/useLoad'
import AsyncState from './AsyncState.vue'
import KindTag from './KindTag.vue'

const props = defineProps({ ids: Array, limit: { type: Number, default: 2 } })
const expanded = ref(false)
const shown = computed(() => expanded.value ? props.ids : props.ids.slice(0, props.limit))
const dialog = ref(null)
const selected = ref(null)
const { data, error, loading, reload } = useLoad(() => lab.evidence(selected.value), { immediate: false })

const open = (id) => {
  selected.value = id
  data.value = null
  dialog.value.showModal()
  reload()
}
</script>
