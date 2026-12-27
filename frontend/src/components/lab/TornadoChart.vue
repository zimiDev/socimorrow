<template>
  <figure class="chart">
    <figcaption>{{ title }} <KindTag kind="estimate" /></figcaption>
    <p class="fine">{{ $t('lab.risk.tornadoHelp') }}</p>
    <div ref="box" class="plot">
      <div v-for="row in rows" :key="row.parameter" class="tornado-row">
        <code>{{ row.parameter }}</code>
        <svg :width="width" height="26" role="img" :aria-label="$t('lab.risk.tornadoRow', { parameter: row.parameter, low: formatNumber(row.low), high: formatNumber(row.high) })">
          <rect :x="x(row.low)" y="5" :width="x(0) - x(row.low)" height="16" fill="#3987E5" rx="2"><title>{{ row.lowValue }}: {{ formatNumber(row.low) }}</title></rect>
          <rect :x="x(0)" y="5" :width="x(row.high) - x(0)" height="16" fill="#FF4500" rx="2"><title>{{ row.highValue }}: {{ formatNumber(row.high) }}</title></rect>
          <line class="zero" :x1="x(0)" :x2="x(0)" y1="0" y2="26" />
        </svg>
        <p class="fine">{{ formatNumber(row.low) }} ({{ row.parameter }} = {{ row.lowValue }}) · +{{ formatNumber(row.high) }} ({{ row.highValue }}) · {{ $t('lab.risk.slope') }} {{ formatNumber(row.slope) }}</p>
        <Evidence :ids="row.evidence" />
      </div>
    </div>
  </figure>
</template>

<script setup>
import { computed, ref } from 'vue'
import { scaleLinear } from 'd3'
import { formatNumber } from '../../utils/labData'
import { useWidth } from '../../utils/useWidth'
import Evidence from './Evidence.vue'
import KindTag from './KindTag.vue'

const props = defineProps({ title: String, rows: Array })
const box = ref(null)
const width = useWidth(box, 300)
const x = computed(() => {
  const span = Math.max(...props.rows.flatMap((r) => [Math.abs(r.low), Math.abs(r.high)])) || 1
  return scaleLinear().domain([-span, span]).range([0, width.value])
})
</script>
