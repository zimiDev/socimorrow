<template>
  <p v-if="loading && !ready" class="state" role="status"><span class="spinner" aria-hidden="true"></span>{{ $t('common.loading') }}</p>
  <div v-else-if="error && !isEmpty" class="state state-error" role="alert">
    <p>{{ error }}</p>
    <button type="button" class="btn secondary" @click="$emit('retry')">{{ $t('common.retry') }}</button>
  </div>
  <div v-else-if="isEmpty || empty" class="state">
    <p>{{ emptyText }}</p>
    <p v-if="isEmpty" class="fine">{{ error }}</p>
    <slot name="empty" />
    <button v-if="isEmpty" type="button" class="btn secondary" @click="$emit('retry')">{{ $t('common.retry') }}</button>
  </div>
  <slot v-else-if="ready" />
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  loading: Boolean,
  error: String,
  status: Number,
  ready: Boolean,
  empty: Boolean,
  emptyText: String
})
defineEmits(['retry'])
// 409 on analysis endpoints means "nothing to analyse yet", not a failure
const isEmpty = computed(() => props.status === 409)
</script>
