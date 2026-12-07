<template>
  <section class="panel dw" aria-labelledby="dw-title">
    <div class="dw-head">
      <h2 id="dw-title">乾重與預測</h2>
      <span class="mode-badge" :class="`mode--${mode}`">{{ MODE_TEXT[mode].badge }}</span>
    </div>
    <p class="muted-2">{{ MODE_TEXT[mode].detail }}。</p>
    <dl class="facts">
      <div><dt>可用的紀錄</dt><dd>{{ garment.validRecords ? `${garment.validRecords} 次` : '還沒有' }}</dd></div>
      <div><dt>乾重（含衣夾）</dt><dd>{{ garment.dryWeightG == null ? '還沒量' : formatGram(garment.dryWeightG) }}</dd></div>
      <div v-if="garment.dryWeightG != null"><dt>量法</dt><dd>{{ garment.dryWeightSource === 'clip' ? '用衣夾量' : '手動輸入＋衣夾重量' }}{{ garment.dryWeightAt ? ` · ${monthDay(garment.dryWeightAt)} ${clock(garment.dryWeightAt)}` : '' }}</dd></div>
    </dl>

    <template v-if="!clips.length">
      <p class="muted">沒有實體衣夾可以量乾重。</p>
    </template>
    <template v-else>
      <div class="ui-field">
        <label for="dw-clip">用哪支衣夾</label>
        <select id="dw-clip" v-model="clipId" class="ui-select">
          <option v-for="c in clips" :key="c.id" :value="c.id">{{ c.name }}{{ busyClipIds.has(c.id) ? '（晾衣中）' : '' }}</option>
        </select>
      </div>
      <div class="tabs" role="tablist" aria-label="量法">
        <button type="button" role="tab" class="ui-btn chip" :aria-selected="how === 'clip'" :aria-pressed="how === 'clip'" @click="how = 'clip'">用衣夾量（推薦）</button>
        <button type="button" role="tab" class="ui-btn chip" :aria-selected="how === 'manual'" :aria-pressed="how === 'manual'" @click="how = 'manual'">手動輸入</button>
      </div>
      <div v-if="how === 'clip'" class="how">
        <p class="muted-2">把<strong>乾的</strong>衣物掛在這支衣夾上，等讀值穩定（約 1 分鐘）後按「量乾重」。量到的重量含衣夾，和晾乾時的重量直接比較，最準。</p>
        <p class="reading">衣夾目前讀到 <strong class="num">{{ readingText }}</strong></p>
        <button type="button" class="ui-btn ui-btn--primary" :disabled="busy || !canMeasure" @click="measure">{{ busy ? '儲存中…' : '量乾重' }}</button>
      </div>
      <form v-else class="how" @submit.prevent="saveManual">
        <div class="ui-field">
          <label for="dw-grams">衣物乾重（g，不含衣夾）</label>
          <input id="dw-grams" v-model.number="grams" class="ui-input" type="number" min="1" max="4999" step="0.1" inputmode="decimal" />
        </div>
        <p class="muted-2">{{ clip?.clipWeightG == null
          ? `${clip?.name ?? '這支衣夾'} 還沒設定衣夾重量，請先到衣夾詳細頁設定，或改用衣夾量。`
          : `會加上 ${clip.name} 的衣夾重量 ${formatGram(clip.clipWeightG)}。廚房秤的誤差會讓預測偏差，可以的話用衣夾量。` }}</p>
        <button type="submit" class="ui-btn ui-btn--primary" :disabled="busy || clip?.clipWeightG == null || !(grams > 0 && grams < 5000)">{{ busy ? '儲存中…' : '儲存乾重' }}</button>
      </form>
    </template>
    <p v-if="error" class="ui-note ui-note--error" role="alert">{{ error }}</p>
    <button v-if="garment.dryWeightG != null" type="button" class="ui-btn ui-btn--ghost clear" :disabled="busy" @click="clear">清除乾重</button>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { dryingApi, dryingState, type Garment } from '../../composables/useDrying';
import { MODE_TEXT, garmentMode } from '../../composables/usePrediction';
import { clock, monthDay } from '../../utils/format';
import { formatGram, gramText } from '../../utils/weight';

const props = defineProps<{ garment: Garment }>();
const mode = computed(() => garmentMode(props.garment));

const clips = computed(() => dryingState.clips.value.filter((c) => !c.demo));
const busyClipIds = computed(() => new Set(dryingState.sessions.value.map((s) => s.clipId)));
const clipId = ref<string | null>(null);
// Default: a real clip that is not drying anything (the one the garment can hang on now).
watch(clips, (list) => {
  if (!clipId.value || !list.some((c) => c.id === clipId.value)) clipId.value = (list.find((c) => !busyClipIds.value.has(c.id)) ?? list[0])?.id ?? null;
}, { immediate: true });
const clip = computed(() => clips.value.find((c) => c.id === clipId.value) ?? null);

const how = ref<'clip' | 'manual'>('clip');
const grams = ref<number>(0);
const busy = ref(false);
const error = ref('');

const readingText = computed(() => {
  const c = clip.value;
  if (!c) return '—';
  if (busyClipIds.value.has(c.id)) return '晾衣中，量不到乾重';
  if (!c.online || !c.latest) return '沒有資料（衣夾離線）';
  const at = new Date(c.latest.timestamp).getTime();
  return gramText(c.latest.hx711_raw, at, c.scales) ?? '還沒有重量校正';
});
const canMeasure = computed(() => !!clip.value && clip.value.online && !busyClipIds.value.has(clip.value.id));

// The server checks everything again (clip busy, stale, no calibration…) and says what is wrong.
async function run(work: () => Promise<unknown>) {
  busy.value = true; error.value = '';
  try { await work(); } catch (err) { error.value = `沒有儲存：${(err as Error).message}`; } finally { busy.value = false; }
}
const measure = () => clip.value && run(() => dryingApi.setDryWeight(props.garment.id, { source: 'clip', clip_id: clip.value!.id }));
const saveManual = () => clip.value && run(() => dryingApi.setDryWeight(props.garment.id, { source: 'manual', clip_id: clip.value!.id, grams: grams.value }));
const clear = () => run(() => dryingApi.clearDryWeight(props.garment.id));
</script>

<style scoped>
.dw { display: flex; flex-direction: column; gap: 14px; }
.dw-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.mode-badge { flex: 0 0 auto; padding: 2px 10px; border-radius: 999px; font-size: 0.875rem; font-weight: 700; color: var(--ac); border: 1px solid var(--ac); }
.mode-badge.mode--estimate { color: var(--tx2); border-color: var(--bd2); }
.muted-2 { color: var(--tx2); font-size: 0.9375rem; }
.facts { display: flex; flex-direction: column; gap: 8px; margin: 0; }
.facts div { display: flex; justify-content: space-between; gap: 12px; padding: 10px 14px; border-radius: 10px; background: var(--sf2); }
.facts dt { color: var(--mu); }
.facts dd { margin: 0; font-weight: 700; text-align: right; }
.tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.chip[aria-pressed='true'] { background: var(--inv); border-color: var(--inv); color: var(--inv-tx); }
.how { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; }
.how .ui-field { align-self: stretch; }
.reading { font-size: 1rem; }
.clear { align-self: flex-start; }
</style>
