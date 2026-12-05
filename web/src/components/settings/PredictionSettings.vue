<template>
  <div class="ps">
    <p v-if="loadError" class="ui-note ui-note--error" role="alert">{{ loadError }}</p>

    <!-- service and model -->
    <section class="block" aria-labelledby="ps-service">
      <h4 id="ps-service">服務與模型</h4>
      <dl class="rows">
        <div><dt>預測服務</dt><dd><span :class="['badge', serviceTone]">{{ serviceText }}</span></dd></div>
        <div><dt>最後一輪</dt><dd>{{ status?.updatedAt ? `${when(status.updatedAt)}（${agoText(now - status.updatedAt)}）` : '從未執行' }}{{ status?.cycleMs != null ? ` · ${Math.round(status.cycleMs)} ms` : '' }}</dd></div>
        <div v-if="status?.chain.length"><dt>使用的方法</dt><dd>{{ status.chain.map(sourceLabel).join(' → ') }}{{ status.shadow.length ? `（比較：${status.shadow.map(sourceLabel).join('、')}）` : '' }}</dd></div>
        <div v-for="m in status?.models ?? []" :key="m.method"><dt>{{ sourceLabel(m.method) }}模型</dt>
          <dd>{{ when(m.trainedAt) }} 訓練 · {{ m.nSessions }} 筆紀錄{{ m.cvMaeH == null ? '' : ` · 驗證誤差 ${m.cvMaeH.toFixed(2)} 小時` }}</dd></div>
        <div v-if="status?.lastTrain"><dt>最後一次訓練</dt>
          <dd>{{ when(status.lastTrain.at) }}（{{ TRAIN_REASON[status.lastTrain.reason] ?? status.lastTrain.reason }}）· {{ status.lastTrain.promoted ? '已換上' : '比現行的差，沒有換上' }}{{ status.lastTrain.cvMaeH == null ? '' : ` · ${status.lastTrain.cvMaeH.toFixed(2)} 小時` }}</dd></div>
      </dl>
    </section>

    <!-- automatic retraining -->
    <section class="block" aria-labelledby="ps-auto">
      <h4 id="ps-auto">自動重新訓練</h4>
      <div class="fields">
        <div class="ui-field">
          <label for="ps-hour">每天固定訓練</label>
          <select id="ps-hour" class="ui-select" :value="String(settings.predict_retrain_hour)" :disabled="saving"
            @change="save({ predict_retrain_hour: parseNullable(($event.target as HTMLSelectElement).value) })">
            <option value="null">不自動</option>
            <option v-for="h in 24" :key="h - 1" :value="String(h - 1)">每天 {{ String(h - 1).padStart(2, '0') }}:00</option>
          </select>
        </div>
        <div class="ui-field">
          <label for="ps-delay">有新紀錄後</label>
          <select id="ps-delay" class="ui-select" :value="String(settings.predict_retrain_delay_min)" :disabled="saving"
            @change="save({ predict_retrain_delay_min: parseNullable(($event.target as HTMLSelectElement).value) })">
            <option value="null">不自動</option>
            <option v-for="m in DELAYS" :key="m" :value="String(m)">{{ delayText(m) }}</option>
          </select>
        </div>
      </div>
      <p v-if="saveError" class="ui-note ui-note--error" role="alert">{{ saveError }}</p>
      <p class="note">{{ scheduleText }}</p>
      <p class="note muted">台北時間。新紀錄 = 用「已乾」收衣、標註有效的紀錄。訓練完用留一件衣物交叉驗證，誤差沒有變差才換上新模型。EKF 不需要訓練。</p>
    </section>

    <!-- manual retraining -->
    <section class="block" aria-labelledby="ps-manual">
      <h4 id="ps-manual">手動重新訓練</h4>
      <div class="manual">
        <button type="button" class="ui-btn" :disabled="requesting || !!pending" @click="retrain">
          {{ pending ? (pending.startedAt ? '訓練中…' : '等待預測服務…') : requesting ? '送出中…' : '立即重新訓練' }}
        </button>
        <span class="note">{{ requestText }}</span>
      </div>
      <p v-if="requestError" class="ui-note ui-note--error" role="alert">{{ requestError }}</p>
    </section>

    <!-- errors -->
    <section class="block" aria-labelledby="ps-errors">
      <h4 id="ps-errors">錯誤</h4>
      <p v-if="!status?.recentErrors.length" class="note">{{ status?.updatedAt ? '預測服務這次啟動以來沒有錯誤。' : '預測服務還沒有執行過。' }}</p>
      <ul v-else class="errors">
        <li v-for="e in status.recentErrors" :key="`${e.step}:${e.message}`" :class="{ current: e.step in status.errors }">
          <div class="err-head">
            <strong>{{ STEP_TEXT[e.step] ?? e.step }}</strong>
            <span class="note">{{ e.step in status.errors ? '最近一輪仍發生' : '已沒有再發生' }} · {{ when(e.lastAt) }}{{ e.count > 1 ? ` · 共 ${e.count} 次（從 ${when(e.firstAt)}）` : '' }}</span>
          </div>
          <code>{{ e.message }}</code>
        </li>
      </ul>
      <p class="note muted">只保留預測服務這次啟動以來的錯誤（最多 20 種）；完整紀錄用 <code>make logs s=predictor</code>。</p>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useSettings, type Settings } from '../../composables/useSettings';
import { STEP_TEXT, TRAIN_REASON, fetchPredictorStatus, requestRetrain, sourceLabel, type PredictorStatus } from '../../composables/usePrediction';
import { agoText, clock, monthDay } from '../../utils/format';

const emit = defineEmits<{ status: [value: PredictorStatus | null] }>();
const { settings, saveSettings } = useSettings();
const DELAYS = [0, 10, 30, 60, 120, 360];
const when = (at: number) => `${monthDay(at)} ${clock(at)}`;
const delayText = (m: number) => (m === 0 ? '立刻' : m % 60 === 0 ? `${m / 60} 小時後` : `${m} 分鐘後`);
const parseNullable = (value: string) => (value === 'null' ? null : Number(value));

const now = ref(Date.now());
const status = ref<PredictorStatus | null>(null);
const loadError = ref('');
async function load() {
  now.value = Date.now();
  try { status.value = await fetchPredictorStatus(); loadError.value = ''; } catch (err) {
    loadError.value = `無法讀取預測服務狀態：${(err as Error).message}`;
  }
  emit('status', status.value);
}
// Every 10 s while a retrain waits (the predictor runs once a minute), otherwise every 30 s.
let timer: ReturnType<typeof setTimeout> | undefined;
function tick() { void load().finally(() => { timer = setTimeout(tick, pending.value ? 10000 : 30000); }); }
onMounted(tick);
onUnmounted(() => clearTimeout(timer));

const serviceText = computed(() => !status.value ? '讀取中' : !status.value.online ? '未連線' : !status.value.enabled ? '執行中（即時預測已關閉）' : '執行中');
const serviceTone = computed(() => !status.value?.online ? 'badge-offline' : 'badge-online');

// ---------------------------------------------------------------- automatic retraining
const saving = ref(false);
const saveError = ref('');
async function save(patch: Partial<Settings>) {
  saving.value = true; saveError.value = '';
  try { await saveSettings(patch); void load(); } catch (err) { saveError.value = `沒有儲存：${(err as Error).message}`; } finally { saving.value = false; }
}
const scheduleText = computed(() => {
  const sc = status.value?.schedule;
  if (!status.value?.online || !sc) return '預測服務沒有在執行，設定會在它啟動後生效。';
  const parts: string[] = [];
  if (sc.newRecordsAt) parts.push(`有新紀錄，預計 ${when(sc.newRecordsAt)} 訓練`);
  if (sc.nextDailyAt) parts.push(`下次每日訓練 ${when(sc.nextDailyAt)}`);
  // The predictor reads the settings at the start of each run, so a change shows up within a minute.
  const stale = sc.dailyHour !== settings.predict_retrain_hour || sc.delayMin !== settings.predict_retrain_delay_min;
  return (parts.length ? parts.join('；') : '目前沒有開啟自動訓練，只在按「立即重新訓練」時訓練') + (stale ? '（設定剛改，下一輪生效）' : '');
});

// ---------------------------------------------------------------- manual retraining
const requesting = ref(false);
const requestError = ref('');
const pending = computed(() => status.value?.requests.find((r) => r.doneAt == null) ?? null);
const lastDone = computed(() => status.value?.requests.find((r) => r.doneAt != null) ?? null);
async function retrain() {
  requesting.value = true; requestError.value = '';
  try { await requestRetrain(); await load(); } catch (err) { requestError.value = `沒有送出：${(err as Error).message}`; } finally { requesting.value = false; }
}
const requestText = computed(() => {
  if (pending.value) return status.value?.online ? '預測服務下一輪（最多約 1 分鐘）會處理。' : '預測服務沒有在執行，會在它啟動後處理。';
  const r = lastDone.value?.result as { error?: string; promoted?: boolean; cv_mae_h?: number; version?: string } | null | undefined;
  if (!lastDone.value || !r) return '用目前所有紀錄重新訓練隨機森林。';
  if (r.error) return `上次（${when(lastDone.value.doneAt!)}）失敗：${r.error}`;
  return `上次 ${when(lastDone.value.doneAt!)}：${r.promoted ? '已換上新模型' : '新模型比較差，沒有換上'}${r.cv_mae_h != null ? `（驗證誤差 ${r.cv_mae_h.toFixed(2)} 小時）` : ''}`;
});
</script>

<style scoped>
.ps { display: flex; flex-direction: column; gap: 20px; margin-top: 16px; }
.block { display: flex; flex-direction: column; gap: 10px; padding-top: 16px; border-top: 1px solid var(--color-hairline); }
h4 { font-size: 0.9375rem; font-weight: 700; }
.rows { display: flex; flex-direction: column; gap: 8px; margin: 0; font-size: 0.875rem; }
.rows div { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; }
.rows dt { flex: 0 0 auto; color: var(--mu); }
.rows dd { margin: 0; text-align: right; overflow-wrap: anywhere; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.manual { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.note { font-size: 0.875rem; line-height: 1.6; color: var(--tx2); }
.note.muted { color: var(--mu); }
.errors { display: flex; flex-direction: column; gap: 8px; list-style: none; padding: 0; margin: 0; }
.errors li { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--bd); background: var(--sf2); }
.errors li.current { border-color: var(--wa-bd); background: var(--wa-soft); }
.err-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; font-size: 0.875rem; }
.errors code { font-size: 0.8125rem; overflow-wrap: anywhere; white-space: pre-wrap; }
</style>
