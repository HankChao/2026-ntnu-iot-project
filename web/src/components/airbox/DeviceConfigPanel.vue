<template>
  <div class="management-layout">
    <!-- Remote Config Panel -->
    <div class="card config-card">
      <h3 class="section-title">遠端傳輸頻率與雲端上傳設定</h3>
      <p class="section-desc">修改後即時透過 MQTT Command 通道推播並儲存至盒子</p>

      <div class="config-field">
        <label class="field-label">感測器回報頻率 (Sensor Interval)</label>
        <IntervalSlider v-model="config.sensor_interval" :min="5" :max="600" />
      </div>

      <div class="config-field">
        <label class="field-label">狀態回報頻率 (Status Interval)</label>
        <IntervalSlider v-model="config.status_interval" :min="30" :max="1800" />
      </div>

      <div class="toggles-grid">
        <label class="checkbox-label">
          <input type="checkbox" v-model="config.lass_upload" />
          <span>啟用 LASS HTTP 雲端上傳</span>
        </label>
        <label class="checkbox-label">
          <input type="checkbox" v-model="config.mqtt_upload" />
          <span>啟用中央 MQTT 即時串流</span>
        </label>
      </div>

      <div class="config-actions">
        <button @click="saveConfig" class="btn btn-primary" :disabled="saving">
          {{ saving ? '套用中...' : '儲存並推送至盒子' }}
        </button>
        <span v-if="saveSuccess" class="save-msg">✓ 設定已成功推送！</span>
      </div>
    </div>

    <!-- Right: hardware maintenance, then whatever the page adds (the stored-dates calendar) -->
    <div class="maintenance-column">
      <!-- Hardware Maintenance Actions -->
      <div class="card maintenance-card">
        <h3 class="section-title">硬體現場維護指令</h3>
        <p class="section-desc">直接向 ATmega2560 MCU 或主機發送硬體維護控制訊號</p>

        <div v-if="actionNotice" class="action-banner" :class="actionNotice.type">
          {{ actionNotice.msg }}
        </div>

        <div class="action-buttons">
          <button @click="confirmCommand('trigger_co2_cal')" class="btn btn-sm">
            Senseair S8 CO2 歸零校正
          </button>
          <button @click="confirmCommand('trigger_pms_reset')" class="btn btn-sm">
            PMS7003 感測器硬體重置
          </button>
          <button @click="confirmCommand('trigger_backfill')" class="btn btn-sm">
            觸發歷史資料補傳
          </button>
          <button
            @click="confirmCommand('reboot')"
            class="btn btn-sm btn-danger"
          >
            遠端重啟主機
          </button>
        </div>
      </div>

      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
// An air box's remote settings (report intervals, uploads; pushed to the box over MQTT) and the
// hardware maintenance commands. The box's own answer to a command arrives over /ws (command_ack).
import { ref, watch } from 'vue';
import IntervalSlider from '../IntervalSlider.vue';
import { devicesApi, type DeviceConfig } from '../../api/devices.api';

const props = defineProps<{
  deviceId: string;
  initialConfig: Partial<DeviceConfig> | null;
  lastAck: { action: string; success: boolean } | null;
}>();

const config = ref({ sensor_interval: 60, status_interval: 300, lass_upload: true, mqtt_upload: true });
watch(() => props.initialConfig, (value) => { if (value) config.value = { ...config.value, ...value }; }, { immediate: true });

const saving = ref(false);
const saveSuccess = ref(false);
async function saveConfig() {
  saving.value = true;
  saveSuccess.value = false;
  try {
    await devicesApi.setConfig(props.deviceId, config.value);
    saveSuccess.value = true;
    setTimeout(() => (saveSuccess.value = false), 4000);
  } catch (err) {
    alert(`儲存設定失敗: ${(err as Error).message}`);
  } finally {
    saving.value = false;
  }
}

const actionNotice = ref<{ type: 'success' | 'error'; msg: string } | null>(null);
let noticeTimer: ReturnType<typeof setTimeout> | undefined;
function showNotice(notice: { type: 'success' | 'error'; msg: string }) {
  actionNotice.value = notice;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { if (actionNotice.value?.type === 'success') actionNotice.value = null; }, 5000);
}

const PROMPTS: Record<string, string> = {
  trigger_co2_cal: '確定要觸發 Senseair S8 大氣 400ppm 歸零校正？\n請確認盒子位於戶外新鮮空氣中至少 20 分鐘！',
  trigger_pms_reset: '確定要觸發 PMS7003 感測器硬體 Reset 重啟脈衝？',
  trigger_backfill: '確定要觸發盒子補傳歷史 CSV 資料？盒子將自動比對伺服器缺漏日誌並上傳。',
  reboot: '【警告】確定要遠端重啟樹莓派主機？重啟期間所有監測與通訊將中斷約 1 分鐘。',
};
async function confirmCommand(action: string) {
  if (!confirm(PROMPTS[action] ?? `確定要向盒子發送指令 [${action}]？`)) return;
  actionNotice.value = null;
  try {
    await devicesApi.command(props.deviceId, action);
    showNotice({ type: 'success', msg: `✓ 指令 [${action}] 已成功透過 MQTT 送達盒子！` });
  } catch (err) {
    showNotice({ type: 'error', msg: `指令發送失敗: ${(err as Error).message || '未知錯誤'}` });
  }
}

// The box reports back when it carried a command out.
watch(() => props.lastAck, (ack) => {
  if (ack) showNotice(ack.success
    ? { type: 'success', msg: `✓ 盒子回報指令 [${ack.action}] 已執行` }
    : { type: 'error', msg: `盒子回報指令 [${ack.action}] 執行失敗` });
});
</script>

<style scoped>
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
.management-layout {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
}
@media (max-width: 900px) {
  .management-layout { grid-template-columns: 1fr; }
}
.maintenance-column {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.config-card, .maintenance-card { padding: 20px; }
.config-field { margin-bottom: 16px; }
.field-label {
  display: block;
  font-size: 0.8125rem;
  font-weight: 500;
  margin-bottom: 8px;
}
.toggles-grid {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px;
  background: var(--color-canvas-subtle, #f8fafc);
  border-radius: 6px;
}
.checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8125rem;
  cursor: pointer;
}
.config-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 16px;
}
.save-msg {
  color: var(--color-success);
  font-size: 0.8125rem;
  font-weight: 500;
}
.action-banner {
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 0.8125rem;
  margin-bottom: 12px;
}
.action-buttons {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.btn-danger {
  color: var(--color-danger, #e11d48);
  border-color: var(--err-bd);
}
.btn-danger:hover { background: var(--err-soft); }
.action-banner.success {
  background: var(--ok-soft);
  color: var(--ok-tx);
  border: 1px solid var(--ok-bd);
}
.action-banner.error {
  background: var(--err-soft);
  color: var(--err-tx);
  border: 1px solid var(--err-bd);
}
</style>
