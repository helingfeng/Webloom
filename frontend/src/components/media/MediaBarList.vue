<script setup lang="ts">
import { computed } from 'vue'

export interface BarItem {
  label: string
  value: number
  hint?: string
  color?: string
}

const props = defineProps<{ items: BarItem[]; emptyText?: string; valueFormatter?: (value: number) => string }>()

const max = computed(() => Math.max(1, ...props.items.map(i => i.value)))
const palette = ['#138575', '#2b9f8f', '#45b3a2', '#6cc5b6', '#9ad8cd', '#c8ebe4']

function pct(value: number) {
  return Math.max(value > 0 ? 4 : 0, Math.round((value / max.value) * 100))
}
function show(value: number) {
  return props.valueFormatter ? props.valueFormatter(value) : value.toLocaleString()
}
</script>

<template>
  <div v-if="!items.length" class="mbl-empty">{{ emptyText || '暂无数据' }}</div>
  <div v-else class="mbl">
    <div v-for="(item, index) in items" :key="item.label + index" class="mbl-row">
      <div class="mbl-head">
        <span class="mbl-label" :title="item.label">{{ item.label }}</span>
        <span class="mbl-value">{{ show(item.value) }}<span v-if="item.hint" class="mbl-hint"> · {{ item.hint }}</span></span>
      </div>
      <div class="mbl-track">
        <div class="mbl-bar" :style="{ width: `${pct(item.value)}%`, background: item.color || palette[index % palette.length] }" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.mbl { display:flex; flex-direction:column; gap:12px; }
.mbl-empty { color:#a3b3ae; font-size:12px; padding:18px 0; text-align:center; }
.mbl-row { display:flex; flex-direction:column; gap:5px; }
.mbl-head { display:flex; align-items:center; justify-content:space-between; gap:8px; }
.mbl-label { font-size:12px; color:#405a53; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.mbl-value { font-size:11px; color:#547069; font-family:var(--wb-font-mono); white-space:nowrap; }
.mbl-hint { color:#8ca09a; font-family:inherit; }
.mbl-track { height:8px; border-radius:999px; background:#eef5f3; overflow:hidden; }
.mbl-bar { height:100%; border-radius:999px; transition:width .35s ease; }
</style>
