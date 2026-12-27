<template>
  <form class="box" @submit.prevent="submit">
    <div class="grid-fields">
      <label>{{ $t('lab.scenarios.type') }}<select v-model="form.type"><option v-for="(fields, type) in INTERVENTION_FIELDS" :key="type" :value="type">{{ $t(`lab.intervention.${type}`) }}</option></select></label>
      <label>{{ $t('lab.chart.tick') }}<input v-model="form.tick" type="number" min="0" :max="ticks - 1" required /></label>
      <label v-for="field in INTERVENTION_FIELDS[form.type]" :key="field" :class="{ wide: field === 'text' }"><code>{{ field }}</code>
        <input v-model="form[field]" :type="field === 'text' || field === 'followee' ? 'text' : 'number'" step="any" :required="required(field)" :maxlength="field === 'text' ? 1000 : null" />
      </label>
      <label>{{ $t('lab.scenarios.targetGroup') }}<select v-model="form.group"><option value="">{{ $t('lab.scenarios.everyone') }}</option><option v-for="g in groups" :key="g" :value="g">{{ g }}</option></select></label>
      <label>{{ $t('lab.scenarios.fraction') }}<input v-model="form.fraction" type="number" min="0" max="1" step="any" /></label>
    </div>
    <p v-if="hint" class="fine">{{ hint }}</p>
    <button type="submit" class="btn" :disabled="busy">{{ $t('lab.actions.add') }}</button>
  </form>
</template>

<script setup>
import { computed, reactive } from 'vue'
import { useI18n } from 'vue-i18n'
import { INTERVENTION_FIELDS, interventionSpec } from '../../utils/labData'

defineProps({ groups: Array, ticks: Number, busy: Boolean })
const emit = defineEmits(['add'])
const { t } = useI18n()
const form = reactive({ type: 'inject_post', tick: 2, stance: 0.5, group: '', fraction: '' })
const required = (field) => field === 'stance' || field === 'followee'
const hint = computed(() => ({ shift_opinion: t('lab.scenarios.hintShift'), set_activity: t('lab.scenarios.hintActivity') })[form.type])
const submit = () => emit('add', interventionSpec(form))
</script>
