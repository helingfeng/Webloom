<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  points: { date: string; works: number; play_count: number; engagement: number }[]
  metric?: 'works' | 'play_count' | 'engagement'
}>()

const WIDTH = 720
const HEIGHT = 200
const PAD_X = 28
const PAD_TOP = 16
const PAD_BOTTOM = 26

const metric = computed(() => props.metric || 'works')
const values = computed(() => props.points.map(p => Number((p as any)[metric.value] || 0)))
const max = computed(() => Math.max(1, ...values.value))
const stepX = computed(() => (props.points.length > 1 ? (WIDTH - PAD_X * 2) / (props.points.length - 1) : 0))

const coords = computed(() =>
  values.value.map((v, i) => ({
    x: PAD_X + i * stepX.value,
    y: HEIGHT - PAD_BOTTOM - (v / max.value) * (HEIGHT - PAD_TOP - PAD_BOTTOM),
    v,
  }))
)

const linePath = computed(() =>
  coords.value.map((c, i) => `${i === 0 ? 'M' : 'L'}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ')
)
const areaPath = computed(() => {
  if (!coords.value.length) return ''
  const first = coords.value[0]!
  const last = coords.value[coords.value.length - 1]!
  return `${linePath.value} L${last.x.toFixed(1)},${HEIGHT - PAD_BOTTOM} L${first.x.toFixed(1)},${HEIGHT - PAD_BOTTOM} Z`
})

const gridLines = computed(() => [0.25, 0.5, 0.75, 1].map(ratio => ({
  y: HEIGHT - PAD_BOTTOM - ratio * (HEIGHT - PAD_TOP - PAD_BOTTOM),
  value: Math.round(max.value * ratio),
})))

const labels = computed(() => {
  if (!props.points.length) return []
  const count = Math.min(6, props.points.length)
  const indices = new Set<number>()
  for (let i = 0; i < count; i++) indices.add(Math.round((i * (props.points.length - 1)) / Math.max(1, count - 1)))
  return [...indices].sort((a, b) => a - b).map(i => ({ x: PAD_X + i * stepX.value, text: (props.points[i]!.date || '').slice(5) }))
})

const total = computed(() => values.value.reduce((s, v) => s + v, 0))
</script>

<template>
  <div class="mtc">
    <div v-if="!points.length || total === 0" class="mtc-empty">近 {{ points.length }} 天暂无数据</div>
    <svg v-else :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" class="mtc-svg" role="img" aria-label="趋势图">
      <defs>
        <linearGradient id="mtc-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#138575" stop-opacity="0.22" />
          <stop offset="100%" stop-color="#138575" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g v-for="g in gridLines" :key="g.y">
        <line :x1="PAD_X" :x2="WIDTH - PAD_X" :y1="g.y" :y2="g.y" stroke="#edf4f2" stroke-width="1" />
        <text :x="4" :y="g.y + 3" font-size="9" fill="#a3b3ae">{{ g.value }}</text>
      </g>
      <path :d="areaPath" fill="url(#mtc-fill)" />
      <path :d="linePath" fill="none" stroke="#138575" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
      <circle v-for="c in coords" :key="c.x" :cx="c.x" :cy="c.y" r="2.4" fill="#fff" stroke="#138575" stroke-width="1.6">
        <title>{{ c.v }}</title>
      </circle>
      <text v-for="l in labels" :key="l.x" :x="l.x" :y="HEIGHT - 8" font-size="9" fill="#8ca09a" text-anchor="middle">{{ l.text }}</text>
    </svg>
  </div>
</template>

<style scoped>
.mtc { width:100%; }
.mtc-svg { width:100%; height:200px; display:block; }
.mtc-empty { color:#a3b3ae; font-size:12px; text-align:center; padding:64px 0; }
</style>
