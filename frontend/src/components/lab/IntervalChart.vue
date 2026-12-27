<template>
  <figure class="chart">
    <figcaption>{{ title }} <KindTag :kind="kind" /></figcaption>
    <p class="fine">{{ dots ? $t('lab.chart.dots') : $t('lab.chart.interval') }} <template v-if="kind !== 'estimate'">95% CI <KindTag kind="estimate" /></template></p>
    <div ref="box" class="plot">
      <div v-for="row in rows" :key="row.id" class="interval-row">
        <span class="interval-name"><i :style="{ background: row.color }"></i>{{ row.name }}</span>
        <svg :width="width" height="24" role="img" :aria-label="`${row.name}: ${formatNumber(row.value)} ${formatCi(row.ci)}`">
          <line class="axis" x1="0" :x2="width" y1="12" y2="12" />
          <line v-if="zero" class="zero" :x1="x(0)" :x2="x(0)" y1="0" y2="24" />
          <line v-if="row.ci" :x1="x(row.ci[0])" :x2="x(row.ci[1])" y1="12" y2="12" :stroke="row.color" stroke-width="3" />
          <circle v-for="(v, i) in row.points" :key="i" :cx="x(v)" cy="12" r="3.5" :fill="row.color" opacity="0.55"><title>{{ formatNumber(v) }}</title></circle>
          <circle v-if="row.value !== null" :cx="x(row.value)" cy="12" r="6" :fill="row.color" stroke="#16161A" stroke-width="2"><title>{{ formatNumber(row.value) }}</title></circle>
        </svg>
        <span class="interval-value">{{ formatNumber(row.value) }} <span class="fine">{{ formatCi(row.ci) }}</span></span>
      </div>
      <div class="interval-axis"><span>{{ formatNumber(x.domain()[0], 3) }}</span><span>{{ formatNumber(x.domain()[1], 3) }}</span></div>
    </div>
  </figure>
</template>

<script setup>
import { computed, ref } from 'vue'
import { scaleLinear } from 'd3'
import { formatCi, formatNumber } from '../../utils/labData'
import { useWidth } from '../../utils/useWidth'
import KindTag from './KindTag.vue'

// rows: {id, name, color, value, ci, points?}
const props = defineProps({ title: String, kind: String, rows: Array, zero: Boolean, dots: Boolean })
const box = ref(null)
const width = useWidth(box, 300)
const x = computed(() => {
  const values = props.rows.flatMap((r) => [r.value, ...(r.ci ?? []), ...(r.points ?? [])]).filter((v) => v !== null && v !== undefined)
  if (props.zero) values.push(0)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const pad = high === low ? Math.abs(high) * 0.1 || 0.1 : (high - low) * 0.05
  return scaleLinear().domain([low - pad, high + pad]).range([8, Math.max(9, width.value - 8)])
})
</script>
