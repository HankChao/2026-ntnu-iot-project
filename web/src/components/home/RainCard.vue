<template>
  <div class="rain" :class="tone" :role="tone === 'warn' ? 'alert' : undefined">
    <svg class="icon" width="48" height="48" viewBox="0 0 26 26" aria-hidden="true">
      <path d="M7 17a4.5 4.5 0 0 1 .6-9 5.5 5.5 0 0 1 10.6 1.6A3.8 3.8 0 0 1 18 17Z" fill="#9FB3C4" />
      <path d="M9 20l-1 3M13 20l-1 3M17 20l-1 3" stroke="#2E7FC1" stroke-width="1.6" stroke-linecap="round" />
    </svg>
    <div class="text">
      <span class="title">{{ title }}</span>
      <span v-if="detail" class="detail">{{ detail }}</span>
    </div>
    <div v-if="temp != null || hum != null" class="air num">
      <span v-if="temp != null">{{ Math.round(temp) }}<small>°C</small></span>
      <span v-if="hum != null">{{ Math.round(hum) }}<small>%</small></span>
    </div>
  </div>
</template>

<script setup lang="ts">
// warn (yellow): the rain may come before the clothes are dry. info (gray): it rains later today.
defineProps<{ tone: 'warn' | 'info'; title: string; detail?: string; temp?: number | null; hum?: number | null }>();
</script>

<style scoped>
.rain { display: flex; align-items: center; gap: 12px; padding: 16px; border-radius: 16px; }
.rain.info { background: var(--sf2); }
.rain.warn { background: #FFF1E3; color: #8A4B12; }
:root:not([data-theme='light']) .rain.warn { background: #3A2A16; color: #FFD7A8; }
.icon { flex-shrink: 0; }
.text { display: flex; flex-direction: column; gap: 4px; flex-grow: 1; min-width: 0; }
.title { font-size: 1.25rem; font-weight: 700; }
.detail { font-size: 0.875rem; }
.info .detail { color: var(--mu); }
.air { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; font-size: 0.875rem; color: var(--mu); }
.air small { font-size: 0.5rem; }
</style>
