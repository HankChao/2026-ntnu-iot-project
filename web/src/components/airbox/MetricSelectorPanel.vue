<template>
  <!-- Metrics Control Card (All 23 Items Grouped) -->
  <div class="card metrics-control-card">
    <div class="control-header">
      <div>
        <span class="control-title">指標疊加勾選 (共 23 項感測器指標)</span>
        <span class="selected-count-badge font-mono">已選取: {{ activeMetrics.length }} / 23</span>
      </div>
      <div class="preset-buttons">
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('all')">全選 23 項</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('common')">常用推薦</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('temp_rh')">溫濕度</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('pm')">懸浮微粒 (6項)</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('gas')">氣體空氣 (8項)</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('light')">光學照度 (6項)</button>
        <button class="btn btn-subtle btn-xs" @click="applyMetricPreset('clear')">清除</button>
      </div>
    </div>

    <!-- Grouped Metric Toggle Rows -->
    <div class="groups-container">
      <div v-for="g in METRIC_GROUPS" :key="g.id" class="metric-group-row">
        <div class="group-row-header">
          <span class="group-row-title">{{ g.label }}</span>
          <div class="group-quick-actions">
            <button class="btn-link-action" @click="selectGroupMetrics(g.id)">選取本組</button>
            <span class="sep-dot">·</span>
            <button class="btn-link-action" @click="unselectGroupMetrics(g.id)">取消本組</button>
          </div>
        </div>
        <div class="metric-chips-wrap">
          <div
            v-for="def in getMetricsByGroup(g.id)"
            :key="def.key"
            class="metric-chip"
            :class="{ active: activeMetrics.includes(def.key) }"
            @click="toggleMetric(def.key)"
          >
            <span class="color-dot" :style="{ backgroundColor: def.color }"></span>
            <span>{{ def.label }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Manual Y-Axis Ranges -->
    <div v-if="activeMetrics.length > 0" class="ranges-section">
      <div class="ranges-header">
        <span class="ranges-title">Y 軸自訂上下限 (留空則自動縮放)</span>
        <button class="btn btn-subtle btn-xs" @click="resetYRanges">重設上下限</button>
      </div>
      <div class="ranges-grid">
        <div v-for="key in activeMetrics" :key="'range-' + key" class="range-item">
          <span class="color-dot" :style="{ backgroundColor: METRIC_DEFINITIONS[key]?.color }"></span>
          <span class="range-metric-name">{{ METRIC_DEFINITIONS[key]?.shortLabel || key }}</span>
          <input
            type="number"
            placeholder="Min"
            v-model.number="customYMin[key]"
            class="range-input"
          />
          <span class="range-dash">-</span>
          <input
            type="number"
            placeholder="Max"
            v-model.number="customYMax[key]"
            class="range-input"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// Which of the 23 metrics the history chart overlays (grouped, with presets), and each one's
// optional fixed Y range. customYMin / customYMax are the page's reactive objects, edited in place.
import { METRIC_DEFINITIONS, METRIC_GROUPS, type MetricGroup } from '../../constants/metrics';

const props = defineProps<{ customYMin: Record<string, number | null>; customYMax: Record<string, number | null> }>();
const activeMetrics = defineModel<string[]>('activeMetrics', { required: true });

const getMetricsByGroup = (group: MetricGroup) => Object.values(METRIC_DEFINITIONS).filter((m) => m.group === group);

function selectGroupMetrics(group: MetricGroup) {
  const add = getMetricsByGroup(group).map((m) => m.key).filter((k) => !activeMetrics.value.includes(k));
  activeMetrics.value = [...activeMetrics.value, ...add];
}

function unselectGroupMetrics(group: MetricGroup) {
  const keys = new Set(getMetricsByGroup(group).map((m) => m.key));
  activeMetrics.value = activeMetrics.value.filter((k) => !keys.has(k));
}

function toggleMetric(key: string) {
  activeMetrics.value = activeMetrics.value.includes(key)
    ? activeMetrics.value.filter((k) => k !== key)
    : [...activeMetrics.value, key];
}

const PRESETS: Record<string, string[]> = {
  all: Object.keys(METRIC_DEFINITIONS),
  common: ['temp', 'humi', 'pm25_ae', 'co2', 'tvoc'],
  temp_rh: ['temp', 'humi'],
  pm: ['pm1_ae', 'pm25_ae', 'pm10_ae', 'pm1_sp', 'pm25_sp', 'pm10_sp'],
  gas: ['co2', 'ave_co2', 'tvoc', 'eco2', 's_h2', 's_ethanol', 'baseline_tvoc', 'baseline_eco2'],
  light: ['illuminance', 'color_temp', 'ch_r', 'ch_g', 'ch_b', 'ch_c'],
  clear: [],
};
function applyMetricPreset(preset: keyof typeof PRESETS) {
  activeMetrics.value = [...PRESETS[preset]];
}

function resetYRanges() {
  Object.keys(props.customYMin).forEach((k) => { delete props.customYMin[k]; });
  Object.keys(props.customYMax).forEach((k) => { delete props.customYMax[k]; });
}
</script>

<style scoped>
.metrics-control-card {
  padding: 20px;
  margin-bottom: 20px;
}
.control-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  flex-wrap: wrap;
  gap: 10px;
}
.control-title {
  font-size: 0.875rem;
  font-weight: 700;
}
.selected-count-badge {
  margin-left: 8px;
  font-size: 0.6875rem;
  background: var(--color-canvas-subtle, #f1f5f9);
  padding: 2px 8px;
  border-radius: 10px;
  border: 1px solid var(--color-hairline-strong);
  color: var(--color-body);
}
.preset-buttons {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.groups-container {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.metric-group-row {
  background: var(--color-canvas-subtle, #f8fafc);
  border: 1px solid var(--color-hairline);
  border-radius: 8px;
  padding: 12px 16px;
}
.group-row-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.group-row-title {
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--color-ink);
}
.group-quick-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.btn-link-action {
  background: none;
  border: none;
  padding: 0;
  font-size: 0.6875rem;
  color: var(--color-primary, #2563eb);
  cursor: pointer;
  text-decoration: underline;
}
.btn-link-action:hover { color: var(--ac-tx); }
.sep-dot {
  color: var(--color-muted);
  font-size: 0.625rem;
}
.metric-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.metric-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 10px;
  border-radius: 16px;
  border: 1px solid var(--color-hairline-strong);
  background: var(--color-canvas);
  font-size: 0.75rem;
  cursor: pointer;
  user-select: none;
  transition: all 0.15s;
}
.metric-chip:hover { border-color: var(--color-body); }
.metric-chip.active {
  background: var(--sf);
  border-color: var(--color-ink);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  font-weight: 600;
}
.color-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}
.ranges-section {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--color-hairline);
}
.ranges-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.ranges-title {
  font-size: 0.75rem;
  color: var(--color-muted);
  font-weight: 500;
}
.ranges-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}
.range-item {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--sf);
  padding: 4px 8px;
  border-radius: 6px;
  border: 1px solid var(--color-hairline);
}
.range-metric-name {
  font-size: 0.75rem;
  font-weight: 500;
}
.range-input {
  width: 60px;
  padding: 3px 6px;
  font-size: 0.75rem;
  border: 1px solid var(--color-hairline-strong);
  border-radius: 4px;
  text-align: center;
  font-family: var(--font-mono);
}
.range-dash { color: var(--color-muted); }
.btn-xs {
  padding: 2px 8px;
  font-size: 0.75rem;
}
.btn-subtle {
  background: transparent;
  border: 1px solid var(--color-hairline-strong);
  color: var(--color-body);
  border-radius: 4px;
  cursor: pointer;
}
.btn-subtle:hover {
  background: var(--color-hairline);
  color: var(--color-ink);
}
</style>
