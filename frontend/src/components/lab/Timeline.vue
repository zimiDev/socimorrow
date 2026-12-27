<template>
  <div ref="box" class="plot">
    <svg :width="width" :height="scenarios.length * 28 + 22" role="img" :aria-label="$t('lab.scenarios.timeline')">
      <g v-for="(s, i) in scenarios" :key="s.id" :transform="`translate(0 ${i * 28})`">
        <text x="0" y="17">{{ s.name.length > 18 ? `${s.name.slice(0, 17)}…` : s.name }}</text>
        <line class="axis" :x1="left" :x2="width - 8" y1="13" y2="13" />
        <g v-for="item in s.interventions" :key="item.id">
          <circle :cx="x(item.spec.tick)" cy="13" r="6" :fill="styles[s.id].color"><title>{{ $t('lab.chart.tick') }} {{ item.spec.tick }}: {{ item.spec.type }}</title></circle>
        </g>
      </g>
      <text v-for="t in x.ticks(6)" :key="t" :x="x(t)" :y="scenarios.length * 28 + 16" text-anchor="middle">{{ t }}</text>
    </svg>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { scaleLinear } from 'd3'
import { useWidth } from '../../utils/useWidth'

const props = defineProps({ scenarios: Array, ticks: Number, styles: Object })
const box = ref(null)
const width = useWidth(box)
const left = computed(() => Math.min(150, width.value * 0.38))
const x = computed(() => scaleLinear().domain([0, props.ticks]).range([left.value, width.value - 8]))
</script>
