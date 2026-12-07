<template>
  <!-- Summary Statistics Bar -->
  <div v-if="statsSummary.length > 0" class="stats-summary-grid">
    <div v-for="s in statsSummary" :key="s.key" class="card stat-card">
      <div class="stat-top">
        <span class="color-dot" :style="{ backgroundColor: s.color }"></span>
        <span class="stat-name">{{ s.label }}</span>
      </div>
      <div class="stat-val-row">
        <span class="stat-curr">{{ s.latest !== null ? s.latest : '-' }}</span>
        <span class="stat-unit">{{ s.unit }}</span>
      </div>
      <div class="stat-minmax">
        <span>Min: {{ s.min !== null ? s.min : '-' }}</span>
        <span>Avg: {{ s.avg !== null ? s.avg : '-' }}</span>
        <span>Max: {{ s.max !== null ? s.max : '-' }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// Latest / min / avg / max of each chosen metric over the loaded rows. CO2 readings from a sensor
// still warming up (outside 0–10000 ppm) are left out.
import { computed } from 'vue';
import { METRIC_DEFINITIONS, co2Valid } from '../../constants/metrics';

const props = defineProps<{ records: Array<Record<string, any>>; activeMetrics: string[] }>();

const statsSummary = computed(() => {
  if (props.records.length === 0 || props.activeMetrics.length === 0) return [];
  return props.activeMetrics.map((key) => {
    const def = METRIC_DEFINITIONS[key] || { label: key, shortLabel: '', unit: '', color: '#6366f1' };
    const values: number[] = [];
    for (const r of props.records) {
      if (r[key] === undefined || r[key] === null) continue;
      const val = parseFloat(r[key]);
      if (isNaN(val) || (key === 'co2' && !co2Valid(val))) continue;
      values.push(val);
    }
    if (values.length === 0) {
      return { key, label: def.label, unit: def.unit, color: def.color, latest: null, min: null, max: null, avg: null };
    }
    let min = values[0], max = values[0], sum = 0;
    for (const v of values) {
      if (v < min) min = v;
      if (v > max) max = v;
      sum += v;
    }
    return {
      key, label: def.shortLabel || def.label, unit: def.unit, color: def.color,
      latest: values[values.length - 1], min: Number(min.toFixed(1)), max: Number(max.toFixed(1)), avg: Number((sum / values.length).toFixed(1)),
    };
  });
});
</script>

<style scoped>
.color-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}
.stats-summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}
.stat-card { padding: 12px 16px; }
.stat-top {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.stat-name {
  font-size: 0.75rem;
  color: var(--color-body);
  font-weight: 500;
}
.stat-val-row {
  display: flex;
  align-items: baseline;
  gap: 4px;
  margin-bottom: 6px;
}
.stat-curr {
  font-size: 1.25rem;
  font-weight: 700;
  font-family: var(--font-mono);
}
.stat-unit {
  font-size: 0.75rem;
  color: var(--color-muted);
}
.stat-minmax {
  display: flex;
  justify-content: space-between;
  font-size: 0.6875rem;
  color: var(--color-muted);
  font-family: var(--font-mono);
  border-top: 1px dashed var(--color-hairline);
  padding-top: 4px;
}
</style>
