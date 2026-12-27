<template>
  <figure class="chart">
    <figcaption>{{ title }} <KindTag :kind="kind" /> <span v-if="band" class="fine">{{ $t('lab.chart.band') }}</span> <KindTag v-if="band" kind="estimate" /></figcaption>
    <ul v-if="series.length > 1" class="legend">
      <li v-for="s in series" :key="s.id">
        <svg width="24" height="8" aria-hidden="true"><line x1="0" x2="24" y1="4" y2="4" :stroke="s.color" stroke-width="2.5" :stroke-dasharray="s.dash" /></svg>{{ s.name }}
      </li>
    </ul>
    <div ref="box" class="plot">
      <svg :width="width" :height="height" role="img" :aria-label="$t('lab.chart.line', { title })" tabindex="0"
        @pointermove="move" @pointerleave="cursor = null" @keydown="key" @blur="cursor = null">
        <g class="grid">
          <g v-for="t in yTicks" :key="`y${t}`">
            <line :x1="margin.left" :x2="width - margin.right" :y1="y(t)" :y2="y(t)" />
            <text :x="margin.left - 6" :y="y(t) + 4" text-anchor="end">{{ formatNumber(t, 3) }}</text>
          </g>
          <text v-for="t in xTicks" :key="`x${t}`" :x="x(t)" :y="height - 18" text-anchor="middle">{{ t }}</text>
          <text :x="width - margin.right" :y="height - 3" text-anchor="end">{{ $t('lab.chart.tick') }}</text>
        </g>
        <g v-for="p in paths" :key="p.id">
          <path v-if="p.band" :d="p.band" :fill="p.color" opacity="0.14" />
          <path :d="p.line" fill="none" :stroke="p.color" stroke-width="2" :stroke-dasharray="p.dash" stroke-linejoin="round" />
        </g>
        <line v-if="cursor !== null" class="cross" :x1="x(cursor)" :x2="x(cursor)" :y1="margin.top" :y2="height - margin.bottom" />
      </svg>
      <div v-if="cursor !== null" class="tip" :style="tipStyle" aria-live="polite">
        <strong>{{ $t('lab.chart.tick') }} {{ cursor }}</strong>
        <div v-for="row in tipRows" :key="row.id"><i :style="{ background: row.color }"></i>{{ row.name }}: {{ formatNumber(row.y) }}</div>
      </div>
    </div>
    <details>
      <summary>{{ $t('lab.chart.table') }}</summary>
      <div class="table-scroll tall" tabindex="0" role="region" :aria-label="title">
        <table>
          <thead><tr><th>{{ $t('lab.chart.tick') }}</th><th v-for="s in series" :key="s.id">{{ s.name }}</th></tr></thead>
          <tbody><tr v-for="t in allX" :key="t"><th>{{ t }}</th><td v-for="s in series" :key="s.id">{{ formatNumber(lookup.get(s.id).get(t)?.y) }}</td></tr></tbody>
        </table>
      </div>
    </details>
  </figure>
</template>

<script setup>
import { computed, ref } from 'vue'
import { area, line, scaleLinear } from 'd3'
import { formatNumber } from '../../utils/labData'
import { useWidth } from '../../utils/useWidth'
import KindTag from './KindTag.vue'

const props = defineProps({ title: String, kind: String, series: Array, height: { type: Number, default: 240 } })
const margin = { top: 10, right: 10, bottom: 34, left: 48 }
const box = ref(null)
const width = useWidth(box)
const cursor = ref(null)

const points = computed(() => props.series.flatMap((s) => s.points))
const band = computed(() => points.value.some((p) => p.lo !== null))
const allX = computed(() => [...new Set(points.value.map((p) => p.x))].sort((a, b) => a - b))
const lookup = computed(() => new Map(props.series.map((s) => [s.id, new Map(s.points.map((p) => [p.x, p]))])))
const x = computed(() => scaleLinear().domain([allX.value[0] ?? 0, allX.value.at(-1) ?? 1]).range([margin.left, width.value - margin.right]))
const y = computed(() => {
  const values = points.value.flatMap((p) => [p.y, p.lo, p.hi]).filter((v) => v !== null)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const pad = high === low ? Math.abs(high) * 0.1 || 0.1 : 0
  return scaleLinear().domain([low - pad, high + pad]).nice(4).range([props.height - margin.bottom, margin.top])
})
const yTicks = computed(() => y.value.ticks(4))
const xTicks = computed(() => x.value.ticks(Math.max(2, Math.floor(width.value / 90))).filter(Number.isInteger))
const paths = computed(() => props.series.map((s) => ({
  id: s.id,
  color: s.color,
  dash: s.dash,
  line: line().x((p) => x.value(p.x)).y((p) => y.value(p.y))(s.points),
  band: s.points.some((p) => p.lo !== null)
    ? area().defined((p) => p.lo !== null).x((p) => x.value(p.x)).y0((p) => y.value(p.lo)).y1((p) => y.value(p.hi))(s.points)
    : null
})))

const nearest = (value) => allX.value.reduce((best, t) => Math.abs(t - value) < Math.abs(best - value) ? t : best, allX.value[0])
const move = (event) => {
  cursor.value = nearest(x.value.invert(event.clientX - event.currentTarget.getBoundingClientRect().left))
}
const key = (event) => {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
  if (!step) return
  event.preventDefault()
  const at = cursor.value === null ? (step > 0 ? -1 : allX.value.length) : allX.value.indexOf(cursor.value)
  cursor.value = allX.value[Math.min(allX.value.length - 1, Math.max(0, at + step))]
}
const tipRows = computed(() => props.series
  .map((s) => ({ id: s.id, name: s.name, color: s.color, y: lookup.value.get(s.id).get(cursor.value)?.y }))
  .filter((r) => r.y !== undefined))
const tipStyle = computed(() => x.value(cursor.value) > width.value / 2
  ? { right: `${width.value - x.value(cursor.value) + 8}px` }
  : { left: `${x.value(cursor.value) + 8}px` })
</script>
