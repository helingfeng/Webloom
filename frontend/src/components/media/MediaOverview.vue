<script setup lang="ts">
import type { Component } from 'vue'

defineProps<{
  metrics: {
    label: string
    value: string | number
    icon: Component
    tone?: 'teal' | 'blue' | 'amber' | 'violet'
  }[]
}>()
</script>

<template>
  <dl class="media-overview" aria-label="数据概览">
    <div v-for="(metric, index) in metrics" :key="metric.label" class="media-metric"
      :style="{ '--metric-index': index }" :class="`is-${metric.tone ?? 'teal'}`">
      <dt>{{ metric.label }}</dt>
      <dd><Transition name="media-number"><span :key="metric.value">{{ metric.value }}</span></Transition></dd>
      <span class="media-metric-icon" aria-hidden="true"><el-icon><component :is="metric.icon" /></el-icon></span>
    </div>
  </dl>
</template>
