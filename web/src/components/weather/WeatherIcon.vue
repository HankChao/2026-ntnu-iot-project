<template>
  <!-- eslint-disable-next-line vue/no-v-html -- the SVGs are our own files from src/assets/weather -->
  <span v-if="category" class="wx-icon" :style="{ width: `${size}px`, height: `${size}px` }" role="img" :aria-label="CATEGORY_LABEL[category]" v-html="ICONS[category]"></span>
  <span v-else class="wx-icon" :style="{ width: `${size}px`, height: `${size}px` }" aria-hidden="true"></span>
</template>

<script setup lang="ts">
// One of the 7 weather icons, inline so its lines follow the theme (currentColor + CSS variables).
import sunny from '../../assets/weather/sunny.svg?raw';
import partlyCloudy from '../../assets/weather/partly-cloudy.svg?raw';
import cloudy from '../../assets/weather/cloudy.svg?raw';
import overcast from '../../assets/weather/overcast.svg?raw';
import rain from '../../assets/weather/rain.svg?raw';
import thunder from '../../assets/weather/thunder.svg?raw';
import fog from '../../assets/weather/fog.svg?raw';
import { CATEGORY_LABEL, type WeatherCategory } from '../../utils/weatherIcon';

const ICONS: Record<WeatherCategory, string> = {
  sunny, 'partly-cloudy': partlyCloudy, cloudy, overcast, rain, thunder, fog,
};

withDefaults(defineProps<{ category: WeatherCategory | null; size?: number }>(), { size: 34 });
</script>

<style scoped>
.wx-icon { display: inline-block; flex: 0 0 auto; color: var(--tx2); line-height: 0; }
.wx-icon :deep(svg) { width: 100%; height: 100%; display: block; }
.wx-icon :deep(.sun), .wx-icon :deep(.bolt) { stroke: var(--wa); }
.wx-icon :deep(.rain) { stroke: var(--ac); }
.wx-icon :deep(.muted) { stroke: var(--mu); }
.wx-icon :deep(.cloud) { fill: var(--sf); }
</style>
