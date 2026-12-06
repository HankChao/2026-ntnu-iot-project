<template>
  <!-- Filter Card -->
  <div class="card filter-card">
    <div class="filter-row">
      <div class="filter-group">
        <label class="label">監測盒子</label>
        <select v-model="deviceId" class="select-input" @change="emit('device-change')">
          <option v-for="d in devices" :key="d.device_id" :value="d.device_id">
            {{ d.display_name || d.device_id }} ({{ d.device_id }})
          </option>
        </select>
      </div>

      <div class="filter-group">
        <label class="label">開始日期</label>
        <input type="date" v-model="startDate" class="date-input" />
      </div>

      <div class="filter-group">
        <label class="label">結束日期</label>
        <input type="date" v-model="endDate" class="date-input" />
      </div>

      <div class="filter-group">
        <label class="label">取樣步進</label>
        <select v-model="step" class="select-input">
          <option :value="1">1x (原始數據)</option>
          <option :value="5">5x (快速 5 倍)</option>
          <option :value="10">10x (極速 10 倍)</option>
          <option :value="30">30x (高效能 30 倍)</option>
        </select>
      </div>

      <button @click="emit('query')" class="btn btn-primary query-btn" :disabled="loading">
        {{ loading ? '查詢中...' : '查詢資料' }}
      </button>
    </div>

    <!-- Quick Date Presets -->
    <div class="quick-presets-row">
      <span class="preset-label">快速選取：</span>
      <button class="btn btn-subtle btn-xs" @click="applyDateRange('today')">今天</button>
      <button class="btn btn-subtle btn-xs" @click="applyDateRange('last3')">最近 3 天</button>
      <button class="btn btn-subtle btn-xs" @click="applyDateRange('last7')">最近 7 天</button>
      <button class="btn btn-subtle btn-xs" @click="applyDateRange('month')">本月</button>

      <!-- Device Available Dates Chips -->
      <span v-if="availableDates.length > 0" class="dates-sep">|</span>
      <span v-if="availableDates.length > 0" class="preset-label">已存日期：</span>
      <div class="date-chips-wrap">
        <button
          v-for="date in availableDates.slice(-7)"
          :key="date"
          class="chip-date"
          :class="{ active: startDate === date && endDate === date }"
          @click="selectSingleDate(date)"
        >
          {{ date }}
        </button>
        <span v-if="availableDates.length > 7" class="more-dates-hint">
          (+{{ availableDates.length - 7 }} 天)
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// Which air box and which days the history page shows: box, start / end date, sampling step,
// quick ranges and the box's newest stored dates. Changing the box emits device-change; anything
// that should run the query right away emits query.
import { dateString } from '../../utils/airbox';
import type { AirDevice } from '../../api/devices.api';

defineProps<{ devices: AirDevice[]; availableDates: string[]; loading: boolean }>();
const deviceId = defineModel<string>('deviceId', { required: true });
const startDate = defineModel<string>('startDate', { required: true });
const endDate = defineModel<string>('endDate', { required: true });
const step = defineModel<number>('step', { required: true });
const emit = defineEmits<{ query: []; 'device-change': [] }>();

function selectSingleDate(date: string) {
  startDate.value = date;
  endDate.value = date;
  emit('query');
}

function applyDateRange(range: 'today' | 'last3' | 'last7' | 'month') {
  const end = new Date();
  const start = new Date();
  if (range === 'last3') start.setDate(end.getDate() - 2);
  else if (range === 'last7') start.setDate(end.getDate() - 6);
  else if (range === 'month') start.setDate(1);
  startDate.value = dateString(start);
  endDate.value = dateString(end);
  emit('query');
}
</script>

<style scoped>
.filter-card {
  padding: 20px;
  margin-bottom: 20px;
}
.filter-row {
  display: flex;
  gap: 16px;
  align-items: flex-end;
  flex-wrap: wrap;
  margin-bottom: 16px;
}
.filter-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.label {
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--color-body);
}
.select-input,
.date-input {
  padding: 8px 12px;
  border: 1px solid var(--color-hairline-strong);
  border-radius: 6px;
  font-family: inherit;
  font-size: 0.875rem;
  background: var(--color-canvas);
}
.query-btn { height: 38px; }
.quick-presets-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px dashed var(--color-hairline);
  font-size: 0.8125rem;
}
.preset-label {
  color: var(--color-muted);
  font-size: 0.75rem;
  font-weight: 500;
}
.dates-sep {
  color: var(--color-hairline-strong);
  margin: 0 4px;
}
.date-chips-wrap {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  align-items: center;
}
.chip-date {
  background: var(--color-hairline);
  border: 1px solid var(--color-hairline-strong);
  border-radius: 4px;
  padding: 2px 8px;
  font-size: 0.75rem;
  font-family: var(--font-mono);
  cursor: pointer;
  color: var(--color-ink);
  transition: all 0.15s;
}
.chip-date:hover {
  background: var(--color-primary-light, #eff6ff);
  border-color: var(--color-primary, #2563eb);
}
.chip-date.active {
  background: var(--color-primary, #2563eb);
  color: var(--color-on-primary);
  border-color: var(--color-primary, #2563eb);
}
.more-dates-hint {
  font-size: 0.6875rem;
  color: var(--color-muted);
}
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
