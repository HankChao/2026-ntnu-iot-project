<template>
  <div class="main-container">
    <div class="header-row">
      <div>
        <h1 class="page-title">歷程數據查詢與視覺化 (支援全部 23 項感測器指標)</h1>
        <p class="page-desc">查詢環境感測器時序數據、全部 23 項指標自由疊加對比與歷史 CSV 匯出</p>
      </div>
      <div class="header-actions">
        <button
          class="btn btn-secondary"
          @click="exportCSV"
          :disabled="historyData.length === 0 || loading"
        >
          匯出全欄位 CSV (23項)
        </button>
        <button
          class="btn btn-primary"
          @click="exportImage"
          :disabled="historyData.length === 0 || loading"
        >
          下載圖表 PNG
        </button>
      </div>
    </div>

    <HistoryFilterBar v-model:device-id="selectedDeviceId" v-model:start-date="startDate" v-model:end-date="endDate" v-model:step="step"
      :devices="devices" :available-dates="availableDates" :loading="loading" @query="queryHistory" @device-change="onDeviceChange" />

    <!-- All 23 metrics, grouped, with fixed Y ranges -->
    <MetricSelectorPanel v-model:active-metrics="activeMetrics" :custom-y-min="customYMin" :custom-y-max="customYMax" />

    <HistoryStats :records="historyData" :active-metrics="activeMetrics" />

    <!-- Chart Card -->
    <div class="card chart-card">
      <div class="chart-header">
        <div class="chart-title-group">
          <span class="chart-title">感測器時序趨勢圖</span>
          <span v-if="selectedDevice" class="chart-device-tag">
            {{ selectedDevice.display_name || selectedDevice.device_id }}
          </span>
          <span v-if="startDate" class="chart-date-tag">
            {{ startDate }} {{ startDate !== endDate ? '至 ' + endDate : '' }}
          </span>
        </div>
        <span class="chart-count font-mono">資料筆數: {{ historyData.length }}</span>
      </div>

      <SensorChart
        ref="sensorChartRef"
        :records="historyData"
        :active-metrics="activeMetrics"
        :custom-y-min="customYMin"
        :custom-y-max="customYMax"
        empty-text="查無資料或尚未勾選任何指標"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
// History of one MAPS air box over whole days: query, overlay any of the 23 metrics, PNG and CSV.
// A newer query (another box, other days) cancels the one still running, so a slow old answer can
// never replace the newer result.
import { onMounted, onUnmounted, reactive, ref, computed } from 'vue';
import { useRoute } from 'vue-router';
import SensorChart from '../components/SensorChart.vue';
import HistoryFilterBar from '../components/airbox/HistoryFilterBar.vue';
import HistoryStats from '../components/airbox/HistoryStats.vue';
import MetricSelectorPanel from '../components/airbox/MetricSelectorPanel.vue';
import { isAbort } from '../api/client';
import { devicesApi, type AirDevice, type SensorRow } from '../api/devices.api';
import { dateString } from '../utils/airbox';

const route = useRoute();
const sensorChartRef = ref<InstanceType<typeof SensorChart> | null>(null);

const devices = ref<AirDevice[]>([]);
const selectedDeviceId = ref('');
const availableDates = ref<string[]>([]);
const startDate = ref('');
const endDate = ref('');
const step = ref(1);
const loading = ref(false);
const historyData = ref<SensorRow[]>([]);

const activeMetrics = ref<string[]>(['pm25_ae', 'temp', 'humi', 'co2']);
const customYMin = reactive<Record<string, number | null>>({});
const customYMax = reactive<Record<string, number | null>>({});

const selectedDevice = computed(() => devices.value.find((d) => d.device_id === selectedDeviceId.value));

// One controller per kind of request: starting a new one aborts the previous.
let datesAbort: AbortController | null = null;
let historyAbort: AbortController | null = null;
const fresh = (previous: AbortController | null) => { previous?.abort(); return new AbortController(); };
onUnmounted(() => { datesAbort?.abort(); historyAbort?.abort(); });

async function loadDevices() {
  try {
    const data = await devicesApi.list();
    if (!data.devices.length) return;
    devices.value = data.devices;
    const queryId = route.query.id as string;
    const queryDate = route.query.date as string;
    selectedDeviceId.value = queryId && data.devices.some((d) => d.device_id === queryId) ? queryId : data.devices[0].device_id;
    if (!await loadAvailableDates()) return;
    // A date from the link, else the newest stored day, else today.
    const day = queryDate || availableDates.value[availableDates.value.length - 1] || dateString();
    startDate.value = day;
    endDate.value = day;
    await queryHistory();
  } catch (err) {
    console.error('Failed to load devices:', err);
  }
}

// false when a newer request replaced this one.
async function loadAvailableDates(): Promise<boolean> {
  if (!selectedDeviceId.value) return false;
  const controller = datesAbort = fresh(datesAbort);
  try {
    const data = await devicesApi.dates(selectedDeviceId.value, { signal: controller.signal });
    availableDates.value = data.dates || [];
    return true;
  } catch (err) {
    if (isAbort(err)) return false;
    console.error('Failed to load available dates:', err);
    return true;
  }
}

async function onDeviceChange() {
  // The old box's rows and dates must not stay on screen while the new box loads.
  historyAbort?.abort();
  historyData.value = [];
  availableDates.value = [];
  if (!await loadAvailableDates()) return;
  if (availableDates.value.length > 0) {
    const newest = availableDates.value[availableDates.value.length - 1];
    startDate.value = newest;
    endDate.value = newest;
  }
  await queryHistory();
}

async function queryHistory() {
  if (!selectedDeviceId.value) return;
  const controller = historyAbort = fresh(historyAbort);
  loading.value = true;
  try {
    const data = await devicesApi.history(selectedDeviceId.value, { start: startDate.value, end: endDate.value, step: step.value },
      { signal: controller.signal });
    historyData.value = data.records || [];
  } catch (err) {
    if (!isAbort(err)) console.error('Failed to query history:', err);
  } finally {
    if (historyAbort === controller) loading.value = false;
  }
}

function exportImage() {
  const filename = `${selectedDeviceId.value}_${startDate.value}_to_${endDate.value}_chart.png`;
  sensorChartRef.value?.exportImage(filename);
}

// Every column the box records, in the order of the sensor_data table.
const CSV_COLUMNS = ['timestamp', 'temp', 'humi', 'cpu_temp', 'co2', 'ave_co2', 'tvoc', 'eco2', 's_h2', 's_ethanol', 'baseline_tvoc',
  'baseline_eco2', 'illuminance', 'color_temp', 'ch_r', 'ch_g', 'ch_b', 'ch_c', 'pm1_ae', 'pm25_ae', 'pm10_ae', 'pm1_sp', 'pm25_sp', 'pm10_sp'];

function exportCSV() {
  if (historyData.value.length === 0) return;
  const rows = [CSV_COLUMNS.join(','), ...historyData.value.map((r) => CSV_COLUMNS.map((h) => (r[h] !== undefined && r[h] !== null ? r[h] : '')).join(','))];
  const link = document.createElement('a');
  link.setAttribute('href', 'data:text/csv;charset=utf-8,﻿' + encodeURIComponent(rows.join('\n')));
  link.setAttribute('download', `${selectedDeviceId.value}_${startDate.value}_to_${endDate.value}_all_sensors.csv`);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

onMounted(() => { void loadDevices(); });
</script>

<style scoped>
.header-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 20px;
}
.header-actions {
  display: flex;
  gap: 10px;
}
.page-title {
  font-size: 1.375rem;
  font-weight: 700;
  letter-spacing: -0.5px;
}
.page-desc {
  font-size: 0.8125rem;
  color: var(--color-body);
  margin-top: 4px;
}
.chart-card { padding: 24px; }
.chart-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.chart-title-group {
  display: flex;
  align-items: center;
  gap: 10px;
}
.chart-title {
  font-weight: 700;
  font-size: 1rem;
}
.chart-device-tag,
.chart-date-tag {
  background: var(--color-hairline);
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 0.75rem;
  color: var(--color-body);
}
.chart-count {
  font-size: 0.8125rem;
  color: var(--color-muted);
}
</style>
