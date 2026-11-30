<template>
  <div class="fc-scroll">
    <div class="fc" :style="{ width: `${width}px` }">
      <ol class="heads" :style="{ gridTemplateColumns: `repeat(${slots.length}, ${COL}px)` }">
        <li v-for="(slot, i) in slots" :key="slot.start" class="head" :class="{ wet: slot.wet, 'day-start': i > 0 && slot.day }">
          <span class="day muted">{{ slot.day }}</span>
          <span class="time mono">{{ slot.time }}</span>
          <WeatherIcon :category="slot.category" :size="28" />
          <span class="text">{{ slot.weather ?? '—' }}</span>
        </li>
      </ol>

      <span class="label muted">氣溫 °C</span>
      <svg :width="width" :height="TEMP_H" :viewBox="`0 0 ${width} ${TEMP_H}`" role="img" :aria-label="tempAria">
        <rect v-for="band in wetBands" :key="`t${band.x}`" :x="band.x" y="0" :width="band.w" :height="TEMP_H" class="band" />
        <line v-for="x in dayLines" :key="`td${x}`" :x1="x" :x2="x" y1="0" :y2="TEMP_H" class="day-line" />
        <polyline :points="temp.line" class="temp-line" />
        <g v-for="p in temp.points" :key="`tp${p.x}`">
          <circle :cx="p.x" :cy="p.y" r="3.5" class="temp-dot" />
          <text :x="p.x" :y="p.y - 10" text-anchor="middle" class="value">{{ p.label }}</text>
        </g>
      </svg>

      <span class="label muted">降雨機率 %</span>
      <svg :width="width" :height="POP_H" :viewBox="`0 0 ${width} ${POP_H}`" role="img" :aria-label="popAria">
        <rect v-for="band in wetBands" :key="`p${band.x}`" :x="band.x" y="0" :width="band.w" :height="POP_H" class="band" />
        <line v-for="x in dayLines" :key="`pd${x}`" :x1="x" :x2="x" y1="0" :y2="POP_H" class="day-line" />
        <line x1="0" :x2="width" :y1="popY(wetPop)" :y2="popY(wetPop)" class="threshold" />
        <polygon v-if="pop.area" :points="pop.area" class="pop-area" />
        <polyline :points="pop.line" class="pop-line" />
        <g v-for="p in pop.points" :key="`pp${p.x}`">
          <circle :cx="p.x" :cy="p.y" r="3.5" class="pop-dot" :class="{ wet: p.wet }" />
          <text :x="p.x" :y="p.y - 10" text-anchor="middle" class="value" :class="{ wet: p.wet }">{{ p.label }}</text>
        </g>
      </svg>
    </div>
  </div>
</template>

<script setup lang="ts">
// The township forecast as two aligned line charts (temperature, rain probability) under a row of
// time + weather icon + text, one column per 3-hour slot. Plain SVG so every point sits exactly under its
// column and the whole thing scrolls sideways together on a phone. Wet slots get a warning band.
import { computed } from 'vue';
import WeatherIcon from './WeatherIcon.vue';
import type { WeatherCategory } from '../../utils/weatherIcon';

export interface ChartSlot {
  start: string; time: string; day: string; weather: string | null; category: WeatherCategory | null;
  temp: number | null; rain_probability: number | null; wet: boolean;
}

const props = defineProps<{ slots: ChartSlot[]; wetPop: number }>();

const COL = 68;
const TEMP_H = 120;
const POP_H = 100;
const TOP = 26;     // room for the value labels above the highest point
const BOTTOM = 10;

const width = computed(() => props.slots.length * COL);
const cx = (i: number) => i * COL + COL / 2;

const temp = computed(() => {
  const values = props.slots.map((s) => s.temp).filter((v): v is number => v != null);
  let lo = Math.min(...values), hi = Math.max(...values);
  if (!values.length) { lo = 0; hi = 1; }
  if (hi - lo < 4) { const mid = (hi + lo) / 2; lo = mid - 2; hi = mid + 2; }
  const y = (v: number) => TOP + (1 - (v - lo) / (hi - lo)) * (TEMP_H - TOP - BOTTOM);
  const points = props.slots.flatMap((s, i) => (s.temp == null ? [] : [{ x: cx(i), y: y(s.temp), label: `${s.temp}°` }]));
  return { points, line: points.map((p) => `${p.x},${p.y}`).join(' ') };
});

const popY = (v: number) => TOP + (1 - v / 100) * (POP_H - TOP - BOTTOM);
const pop = computed(() => {
  const points = props.slots.flatMap((s, i) => (s.rain_probability == null ? []
    : [{ x: cx(i), y: popY(s.rain_probability), label: `${s.rain_probability}`, wet: s.wet }]));
  const line = points.map((p) => `${p.x},${p.y}`).join(' ');
  const base = popY(0);
  const area = points.length ? `${points[0].x},${base} ${line} ${points[points.length - 1].x},${base}` : '';
  return { points, line, area };
});

// Runs of wet slots as bands; a line where a new day starts.
const wetBands = computed(() => {
  const bands: { x: number; w: number }[] = [];
  props.slots.forEach((s, i) => {
    if (!s.wet) return;
    const last = bands[bands.length - 1];
    if (last && last.x + last.w === i * COL) last.w += COL; else bands.push({ x: i * COL, w: COL });
  });
  return bands;
});
const dayLines = computed(() => props.slots.flatMap((s, i) => (i > 0 && s.day ? [i * COL] : [])));

const describe = (pick: (s: ChartSlot) => number | null, unit: string) => props.slots
  .filter((s) => pick(s) != null).map((s) => `${s.day ? `${s.day} ` : ''}${s.time} ${pick(s)}${unit}`).join('，');
const tempAria = computed(() => `氣溫預報：${describe((s) => s.temp, '度')}`);
const popAria = computed(() => `降雨機率預報：${describe((s) => s.rain_probability, '%')}`);
</script>

<style scoped>
.fc-scroll { overflow-x: auto; padding-bottom: 6px; }
.fc { display: flex; flex-direction: column; }
.heads { display: grid; margin: 0 0 8px; padding: 0; list-style: none; }
.head { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 6px 4px 8px; text-align: center; border-radius: 10px 10px 0 0; }
.head.wet { background: var(--wa-soft); }
.head.day-start { box-shadow: inset 1px 0 0 var(--bd2); }
.day { font-size: 0.75rem; min-height: 1.3em; white-space: nowrap; }
.time { font-size: 0.875rem; font-weight: 700; }
.text { font-size: 0.75rem; color: var(--tx2); line-height: 1.35; min-height: 2.7em; }
.label { position: sticky; left: 0; align-self: flex-start; font-size: 0.8125rem; padding: 6px 0 2px; }
svg { display: block; overflow: visible; }
.band { fill: var(--wa-soft); }
.day-line { stroke: var(--bd2); stroke-width: 1; }
.threshold { stroke: var(--wa-bd); stroke-width: 1; stroke-dasharray: 4 4; }
.temp-line { fill: none; stroke: var(--temp); stroke-width: 2.5; stroke-linejoin: round; }
.temp-dot { fill: var(--sf); stroke: var(--temp); stroke-width: 2; }
.pop-line { fill: none; stroke: var(--ac); stroke-width: 2.5; stroke-linejoin: round; }
.pop-area { fill: var(--ac-soft); }
.pop-dot { fill: var(--sf); stroke: var(--ac); stroke-width: 2; }
.pop-dot.wet { stroke: var(--wa); }
.value { font-size: 12px; fill: var(--tx2); font-family: var(--font-num, inherit); }
.value.wet { fill: var(--wa-tx); font-weight: 700; }
</style>
