<template>
  <div class="main-container">
    <div class="header-nav">
      <router-link to="/devices" class="back-link">← 設備狀況</router-link>
      <div class="header-nav-right">
        <router-link :to="`/history?id=${deviceId}`" class="btn btn-primary btn-sm">
          查看歷史時序圖表 →
        </router-link>
      </div>
    </div>

    <div v-if="loading" class="loading-state">載入盒子即時資料中...</div>

    <div v-else-if="device" class="detail-container">
      <DeviceHeaderCard :device="device" :latest-timestamp="latestTimestamp" :refreshing="refreshing"
        @refresh="loadLatestSensor" @renamed="(d) => (device = { ...device, ...d })" />

      <!-- Real-time 23-metric telemetry -->
      <SensorMetricsGrid :sensor="latestSensor" :uptime-sec="device.uptime_sec" :online="device.online" />

      <!-- Remote settings and maintenance; the stored-dates calendar goes under the commands -->
      <DeviceConfigPanel :device-id="deviceId" :initial-config="config" :last-ack="lastAck">
        <!-- Data Coverage Calendar -->
        <div class="card coverage-card">
          <div class="coverage-header">
            <h3 class="section-title">歷史數據儲存日曆</h3>
            <span class="coverage-count">累計 {{ storedDates.length }} 天</span>
          </div>
          <p class="section-desc">點選任一日期即可跳轉至歷史時序圖表檢視</p>

          <div class="date-tags-grid">
            <router-link
              v-for="d in storedDates"
              :key="d"
              :to="`/history?id=${deviceId}&date=${d}`"
              class="date-tag-link"
            >
              {{ d }}
            </router-link>
            <span v-if="storedDates.length === 0" class="no-dates-hint">
              資料庫中尚無歷史日誌紀錄
            </span>
          </div>
        </div>
      </DeviceConfigPanel>
    </div>
  </div>
</template>

<script setup lang="ts">
// One MAPS air box. Loaded once over REST (device + config, newest reading, stored dates); after that
// the page follows /ws — sensor, status, online and command_ack for this box — and reloads after a
// reconnect. No polling (docs/REALTIME.md).
import { onMounted, onUnmounted, ref } from 'vue';
import { useRoute } from 'vue-router';
import DeviceConfigPanel from '../components/airbox/DeviceConfigPanel.vue';
import DeviceHeaderCard from '../components/airbox/DeviceHeaderCard.vue';
import SensorMetricsGrid from '../components/airbox/SensorMetricsGrid.vue';
import { ApiError } from '../api/client';
import { devicesApi, type AirDevice, type DeviceConfig } from '../api/devices.api';
import { onReconnect, subscribe } from '../realtime/wsClient';

const route = useRoute();
const deviceId = route.params.id as string;

const device = ref<AirDevice | null>(null);
const config = ref<DeviceConfig | null>(null);
const latestSensor = ref<Record<string, any> | null>(null);
const latestTimestamp = ref('');
const storedDates = ref<string[]>([]);
const lastAck = ref<{ action: string; success: boolean } | null>(null);
const loading = ref(true);
const refreshing = ref(false);

async function loadDetail() {
  try {
    const data = await devicesApi.get(deviceId);
    device.value = data.device;
    config.value = data.config;
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 404)) console.error('Failed to load device details:', err);
  } finally {
    loading.value = false;
  }
}

// Also the header's manual refresh button.
async function loadLatestSensor() {
  refreshing.value = true;
  try {
    const { data } = await devicesApi.latestSensor(deviceId);
    latestSensor.value = data;
    latestTimestamp.value = data.timestamp || '';
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 404)) console.error('Failed to load latest sensor:', err);  // 404: no reading yet
  } finally {
    refreshing.value = false;
  }
}

async function loadDates() {
  try {
    storedDates.value = (await devicesApi.dates(deviceId)).dates || [];
  } catch (err) {
    console.error('Failed to load dates:', err);
  }
}

// ---------------------------------------------------------------- realtime (this box only)
const stop = [
  subscribe('sensor', (msg) => {
    if (msg.device_id !== deviceId) return;
    latestSensor.value = { ...msg.sensor, timestamp: msg.timestamp };
    latestTimestamp.value = msg.timestamp;
  }),
  subscribe('status', (msg) => {
    if (msg.device_id !== deviceId || !device.value) return;
    device.value = { ...device.value, version: msg.version ?? device.value.version, uptime_sec: msg.uptime_sec ?? device.value.uptime_sec,
      network: msg.network ?? device.value.network, modules: msg.modules ?? device.value.modules };
  }),
  subscribe('online', (msg) => {
    if (msg.device_id !== deviceId || !device.value) return;
    device.value = { ...device.value, online: msg.online, last_seen: msg.timestamp };
  }),
  subscribe('command_ack', (msg) => {
    if (msg.device_id === deviceId) lastAck.value = { action: msg.action, success: msg.success };
  }),
  onReconnect(() => { void loadDetail(); void loadLatestSensor(); }),
];
onUnmounted(() => stop.forEach((off) => off()));

onMounted(async () => {
  await loadDetail();
  await Promise.all([loadLatestSensor(), loadDates()]);
});
</script>

<style scoped>
.header-nav {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.back-link {
  font-size: 0.875rem;
  color: var(--color-body);
  text-decoration: none;
}
.back-link:hover { color: var(--color-ink); }
.detail-container {
  display: flex;
  flex-direction: column;
  gap: 24px;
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
.coverage-card { padding: 20px; }
.coverage-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}
.coverage-count {
  font-size: 0.75rem;
  color: var(--color-muted);
  font-family: var(--font-mono);
}
.date-tags-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 12px;
}
.date-tag-link {
  display: inline-block;
  background: var(--color-hairline);
  border: 1px solid var(--color-hairline-strong);
  border-radius: 4px;
  padding: 3px 8px;
  font-size: 0.75rem;
  font-family: var(--font-mono);
  color: var(--color-ink);
  text-decoration: none;
  transition: all 0.15s;
}
.date-tag-link:hover {
  background: var(--color-primary, #2563eb);
  color: var(--color-on-primary);
  border-color: var(--color-primary, #2563eb);
}
.no-dates-hint {
  font-size: 0.75rem;
  color: var(--color-muted);
}
</style>
