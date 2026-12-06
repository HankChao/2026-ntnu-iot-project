<template>
  <div class="section-block">
    <div class="section-header-row">
      <div>
        <h2 class="section-title">即時全感測器監測數據 (23 項指標全覽)</h2>
        <p class="section-desc">即時反映 ATmega2560 下位機採集之全部 22 項環境指標與樹莓派主機溫度</p>
      </div>
      <div class="auto-refresh-pill">
        <span class="pulse-indicator" :class="{ online }"></span>
        <span>即時同步中</span>
      </div>
    </div>

    <div v-if="!sensor" class="card empty-sensor-card">
      <span>尚未收到此盒子的感測器回報封包</span>
    </div>

    <!-- One card per sensor group, one box per metric: all from constants/metrics.ts. -->
    <div v-else class="metrics-grid-container">
      <div v-for="group in groups" :key="group.id" class="card metric-group-card">
        <div class="group-header">
          <span class="group-title">{{ group.cardTitle }}</span>
          <span class="group-chip">{{ group.cardChip }}</span>
        </div>
        <div class="metric-items-grid" :class="{ 'cols-3': group.columns === 3, 'cols-4': group.columns === 4 }">
          <div v-for="m in group.metrics" :key="m.key" class="metric-box" :class="{ highlight: m.card.highlight }">
            <div class="metric-box-top">
              <span class="color-dot" :style="{ backgroundColor: m.color }"></span>
              <span class="metric-box-label">{{ m.card.label }}</span>
            </div>
            <div class="metric-box-val-row">
              <span class="metric-box-val font-mono">{{ formatMetric(sensor[m.key], m.card.format) }}</span>
              <span class="metric-box-unit">{{ m.card.unit ?? m.unit }}</span>
            </div>
          </div>
          <!-- The host's uptime is not a sensor reading; it closes the system group. -->
          <div v-if="group.id === 'system'" class="metric-box">
            <div class="metric-box-top">
              <span class="color-dot" style="background-color: #64748b;"></span>
              <span class="metric-box-label">系統連續運轉</span>
            </div>
            <div class="metric-box-val-row">
              <span class="metric-box-val font-mono" style="font-size: 1rem;">{{ formatUptime(uptimeSec) }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// The 23 live readings of an air box, grouped by sensor, drawn from METRIC_GROUPS / METRIC_DEFINITIONS.
import { METRIC_DEFINITIONS, METRIC_GROUPS, formatMetric } from '../../constants/metrics';
import { formatUptime } from '../../utils/airbox';

defineProps<{
  sensor: Record<string, any> | null;  // the newest sensor_data row (or /ws sensor payload)
  uptimeSec?: number;
  online: boolean;
}>();

const groups = METRIC_GROUPS.map((group) => ({
  ...group,
  metrics: Object.values(METRIC_DEFINITIONS).filter((m) => m.group === group.id),
}));
</script>

<style scoped>
.section-block {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.section-header-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
}
.section-title {
  font-size: 1.125rem;
  font-weight: 700;
  letter-spacing: -0.3px;
}
.section-desc {
  font-size: 0.8125rem;
  color: var(--color-body);
  margin-top: 2px;
}
.auto-refresh-pill {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: var(--color-body);
  background: var(--color-canvas);
  border: 1px solid var(--color-hairline-strong);
  padding: 4px 10px;
  border-radius: 16px;
}
.pulse-indicator {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background-color: var(--color-muted);
}
.pulse-indicator.online {
  background-color: var(--color-success, #16a34a);
  box-shadow: 0 0 6px #22c55e;
}
.metrics-grid-container {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.metric-group-card { padding: 18px 20px; }
.group-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--color-hairline);
}
.group-title {
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-ink);
}
.group-chip {
  font-size: 0.6875rem;
  font-family: var(--font-mono);
  background: var(--color-canvas-subtle, #f1f5f9);
  padding: 2px 8px;
  border-radius: 12px;
  color: var(--color-muted);
  border: 1px solid var(--color-hairline-strong);
}
.metric-items-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}
.metric-items-grid.cols-3 { grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); }
.metric-items-grid.cols-4 { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); }
.metric-box {
  background: var(--color-canvas-subtle, #f8fafc);
  border: 1px solid var(--color-hairline);
  border-radius: 8px;
  padding: 10px 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: all 0.15s;
}
.metric-box:hover { border-color: var(--color-hairline-strong); }
.metric-box.highlight {
  background: var(--sf);
  border-color: var(--color-hairline-strong);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
}
.metric-box-top {
  display: flex;
  align-items: center;
  gap: 6px;
}
.metric-box-label {
  font-size: 0.75rem;
  color: var(--color-body);
  font-weight: 500;
}
.metric-box-val-row {
  display: flex;
  align-items: baseline;
  gap: 4px;
}
.metric-box-val {
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--color-ink);
}
.metric-box-unit {
  font-size: 0.75rem;
  color: var(--color-muted);
}
.color-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}
.empty-sensor-card {
  padding: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--color-muted);
  font-size: 0.875rem;
}
</style>
