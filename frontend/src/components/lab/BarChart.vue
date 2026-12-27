<template>
  <figure class="chart">
    <figcaption>{{ title }} <KindTag :kind="kind" /></figcaption>
    <div ref="box" class="plot">
      <svg :width="width" :height="height" role="img" :aria-label="$t('lab.chart.bars', { title })">
        <line class="axis" x1="0" :x2="width" :y1="height - 18" :y2="height - 18" />
        <rect v-for="(row, i) in rows" :key="i" :x="i * step + 1" :y="height - 18 - size(row.value)" :width="Math.max(1, step - 2)" :height="size(row.value)" :fill="color" rx="2">
          <title>{{ row.label }}: {{ formatNumber(row.value) }}</title>
        </rect>
        <text x="0" :y="height - 4">{{ edges[0] }}</text>
        <text :x="width" :y="height - 4" text-anchor="end">{{ edges[1] }}</text>
      </svg>
    </div>
    <details>
      <summary>{{ $t('lab.chart.table') }}</summary>
      <div class="table-scroll tall" tabindex="0" role="region" :aria-label="title">
        <table><tbody><tr v-for="(row, i) in rows" :key="i"><th>{{ row.label }}</th><td>{{ formatNumber(row.value) }}</td></tr></tbody></table>
      </div>
    </details>
  </figure>
</template>

<script setup>
import { computed, ref } from 'vue'
import { max, scaleLinear } from 'd3'
import { formatNumber } from '../../utils/labData'
import { useWidth } from '../../utils/useWidth'
import KindTag from './KindTag.vue'

const props = defineProps({
  title: String,
  kind: String,
  rows: Array,
  edges: { type: Array, default: () => ['-1', '1'] },
  color: { type: String, default: '#FF4500' },
  height: { type: Number, default: 130 }
})
const box = ref(null)
const width = useWidth(box, 300)
const step = computed(() => width.value / Math.max(1, props.rows.length))
const size = computed(() => scaleLinear().domain([0, max(props.rows, (r) => r.value) || 1]).range([0, props.height - 26]))
</script>
