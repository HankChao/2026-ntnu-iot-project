<template>
  <!-- Device Header Card -->
  <div class="card device-header-card">
    <div class="device-header-top">
      <div class="title-area">
        <div v-if="!isEditingName" class="name-row">
          <h1 class="device-name">{{ device.display_name || device.device_id }}</h1>
          <button class="btn-icon" @click="startEditName" title="修改顯示名稱">✏️</button>
        </div>
        <div v-else class="name-edit-row">
          <input
            type="text"
            v-model="nameInput"
            class="name-input"
            placeholder="輸入站點名稱"
            @keyup.enter="saveName"
          />
          <button class="btn btn-primary btn-xs" @click="saveName" :disabled="savingName">
            {{ savingName ? '儲存中...' : '儲存' }}
          </button>
          <button class="btn btn-subtle btn-xs" @click="cancelEdit">取消</button>
        </div>
        <p v-if="isEditingName && nameError" class="name-error" role="alert">{{ nameError }}</p>
        <div class="device-id-row">
          <span class="device-mac font-mono">{{ device.device_id }}</span>
          <span class="device-app-ver">MAPS v{{ device.version || '8.0.0' }}</span>
          <span class="device-mcu-ver">MCU fw: {{ device.mcu_firmware || '2.1.0' }}</span>
        </div>
      </div>

      <div class="status-action-area">
        <StatusBadge :online="device.online" />
        <button
          class="btn btn-subtle btn-xs refresh-btn"
          @click="emit('refresh')"
          :disabled="refreshing"
        >
          {{ refreshing ? '更新中...' : '⟳ 手動更新' }}
        </button>
      </div>
    </div>

    <!-- Hardware specs strip -->
    <div class="specs-strip">
      <div class="spec-item">
        <span class="spec-label">網路位址 (IP)</span>
        <span class="spec-val font-mono">{{ network?.ip || '無連線' }}</span>
      </div>
      <div class="spec-item">
        <span class="spec-label">Wi-Fi SSID</span>
        <span class="spec-val">{{ network?.ssid || '-' }}</span>
      </div>
      <div class="spec-item">
        <span class="spec-label">運轉時間 (Uptime)</span>
        <span class="spec-val">{{ formatUptime(device.uptime_sec) }}</span>
      </div>
      <div class="spec-item">
        <span class="spec-label">最新回報時間</span>
        <span class="spec-val font-mono">{{ formatTimestamp(latestTimestamp || device.last_seen) }}</span>
      </div>
      <div class="spec-item modules-spec">
        <span class="spec-label">運行模組</span>
        <div class="module-chips">
          <span v-for="m in activeModules" :key="m" class="mod-chip">● {{ m }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
// Name (editable, unique between air boxes), versions, status and the hardware strip of an air box.
import { computed, ref } from 'vue';
import StatusBadge from '../StatusBadge.vue';
import { devicesApi, type AirDevice } from '../../api/devices.api';
import { formatTimestamp, formatUptime, jsonField } from '../../utils/airbox';

const props = defineProps<{ device: AirDevice; latestTimestamp?: string | null; refreshing: boolean }>();
const emit = defineEmits<{ refresh: []; renamed: [device: AirDevice] }>();

const network = computed(() => jsonField<{ ip?: string; ssid?: string }>(props.device.network));
const activeModules = computed<string[]>(() => {
  const modules = jsonField<Record<string, boolean>>(props.device.modules);
  const on = modules ? Object.entries(modules).filter(([, v]) => v).map(([k]) => k) : [];
  return on.length ? on : ['wifi', 'mqtt', 'storage_local'];
});

const isEditingName = ref(false);
const nameInput = ref('');
const savingName = ref(false);
const nameError = ref('');

function startEditName() {
  nameInput.value = props.device.display_name || props.device.device_id;
  isEditingName.value = true;
}
function cancelEdit() {
  isEditingName.value = false;
  nameError.value = '';
}
async function saveName() {
  if (!nameInput.value.trim()) return;
  savingName.value = true;
  try {
    const { device } = await devicesApi.rename(props.device.device_id, nameInput.value.trim());
    emit('renamed', device);
    isEditingName.value = false;
    nameError.value = '';
  } catch (err) {
    nameError.value = (err as Error).message || '名稱沒有儲存';  // e.g. 409: another air box already has this name
  } finally {
    savingName.value = false;
  }
}
</script>

<style scoped>
.name-error { margin-top: 6px; font-size: 0.8125rem; color: var(--err-tx); }
.device-header-card { padding: 20px 24px; }
.device-header-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
}
.title-area {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.name-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.device-name {
  font-size: 1.375rem;
  font-weight: 700;
  letter-spacing: -0.5px;
}
.btn-icon {
  background: none;
  border: none;
  cursor: pointer;
  font-size: 0.875rem;
  opacity: 0.6;
}
.btn-icon:hover { opacity: 1; }
.name-edit-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.name-input {
  padding: 4px 8px;
  font-size: 1rem;
  border: 1px solid var(--color-hairline-strong);
  border-radius: 4px;
  width: 200px;
}
.device-id-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.device-mac {
  font-size: 0.8125rem;
  color: var(--color-muted);
}
.device-app-ver,
.device-mcu-ver {
  font-size: 0.6875rem;
  background: var(--color-canvas-subtle, #f1f5f9);
  padding: 2px 6px;
  border-radius: 4px;
  color: var(--color-body);
  font-family: var(--font-mono);
}
.status-action-area {
  display: flex;
  align-items: center;
  gap: 12px;
}
.specs-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  padding-top: 14px;
  border-top: 1px dashed var(--color-hairline);
}
.spec-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.spec-label {
  font-size: 0.6875rem;
  color: var(--color-muted);
  font-weight: 500;
}
.spec-val {
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--color-ink);
}
.module-chips {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}
.mod-chip {
  font-size: 0.6875rem;
  font-family: var(--font-mono);
  background: var(--color-canvas-subtle, #f1f5f9);
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid var(--color-hairline);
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
