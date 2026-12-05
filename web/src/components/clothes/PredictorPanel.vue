<template>
  <section class="panel panel--sm" aria-labelledby="pp-title">
    <h2 id="pp-title">乾燥預測</h2>
    <p v-if="error" class="ui-note ui-note--error" role="alert">{{ error }}</p>
    <dl v-if="status" class="kv">
      <div><dt>即時預測</dt><dd>{{ !status.enabled ? '已在設定關閉' : status.online ? '執行中' : '預測服務沒有在執行' }}</dd></div>
      <div v-if="status.chain.length"><dt>使用的方法</dt><dd>{{ status.chain.map(sourceLabel).join(' → ') }}</dd></div>
      <div v-for="m in status.models" :key="m.method"><dt>{{ sourceLabel(m.method) }}模型</dt>
        <dd>{{ monthDay(m.trainedAt) }} {{ clock(m.trainedAt) }} 訓練 · {{ m.nSessions }} 筆紀錄{{ m.cvMaeH == null ? '' : ` · 驗證誤差 ${m.cvMaeH.toFixed(1)} 小時` }}</dd></div>
      <div><dt>最後更新</dt><dd>{{ status.updatedAt ? `${monthDay(status.updatedAt)} ${clock(status.updatedAt)}` : '從未執行' }}</dd></div>
      <div v-for="(msg, step) in status.errors" :key="step"><dt class="wa-tx">錯誤（{{ step }}）</dt><dd class="wa-tx">{{ msg }}</dd></div>
    </dl>
    <p class="muted small">預測只用重量（HX711）。有紀錄或量過乾重的衣物用 EKF，其他用模型估算；預測服務停止時網站用起始估計，不影響其他功能。說明見 docs/PREDICTION.md。</p>

    <form class="weight" @submit.prevent="saveWeight">
      <div class="ui-field">
        <label for="pp-clip-weight">衣夾重量（g）</label>
        <input id="pp-clip-weight" v-model.number="grams" class="ui-input ui-input--sm" type="number" min="0" max="999" step="0.1" inputmode="decimal" />
      </div>
      <button type="submit" class="ui-btn" :disabled="saving || !validGrams || grams === clip.clipWeightG">{{ saving ? '儲存中…' : '儲存' }}</button>
    </form>
    <p class="muted small">{{ clip.clipWeightG == null ? '還沒設定。' : `目前 ${clip.clipWeightG} g。` }}手動輸入衣物乾重時會加上這個重量（衣夾掛著時，空勾讀值之外多出來的重量，例如電極夾）。用衣夾量乾重就不需要。</p>
    <p v-if="weightError" class="ui-note ui-note--error" role="alert">{{ weightError }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { dryingApi, type Clip } from '../../composables/useDrying';
import { fetchPredictorStatus, sourceLabel, type PredictorStatus } from '../../composables/usePrediction';
import { clock, monthDay } from '../../utils/format';

const props = defineProps<{ clip: Clip }>();

const status = ref<PredictorStatus | null>(null);
const error = ref('');
async function load() {
  try { status.value = await fetchPredictorStatus(); error.value = ''; } catch (err) { error.value = `無法讀取預測服務狀態：${(err as Error).message}`; }
}
let timer: ReturnType<typeof setInterval> | undefined;
onMounted(() => { void load(); timer = setInterval(() => { void load(); }, 60000); });
onUnmounted(() => clearInterval(timer));

const grams = ref<number | null>(props.clip.clipWeightG);
watch(() => props.clip.clipWeightG, (value) => { grams.value = value; });
const validGrams = computed(() => typeof grams.value === 'number' && grams.value >= 0 && grams.value < 1000);
const saving = ref(false);
const weightError = ref('');
async function saveWeight() {
  if (!validGrams.value) return;
  saving.value = true; weightError.value = '';
  try { await dryingApi.setClipWeight(props.clip.id, grams.value); } catch (err) { weightError.value = `沒有儲存：${(err as Error).message}`; } finally { saving.value = false; }
}
</script>

<style scoped>
.kv { display: flex; flex-direction: column; gap: 10px; margin: 0; }
.kv div { display: flex; justify-content: space-between; gap: 12px; }
.kv dt { color: var(--mu); flex: 0 0 auto; }
.kv dd { margin: 0; text-align: right; overflow-wrap: anywhere; }
.weight { display: flex; align-items: flex-end; gap: 10px; }
.weight .ui-field { flex: 1; }
.small { font-size: 0.875rem; }
</style>
