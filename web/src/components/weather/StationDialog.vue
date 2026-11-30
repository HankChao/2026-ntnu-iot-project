<template>
  <dialog ref="dialog" class="st" aria-labelledby="st-title" @close="onClose" @click="onBackdrop">
    <form method="dialog" class="st-body" @submit.prevent="submit">
      <div class="st-head">
        <h2 id="st-title">{{ current ? '更改氣象測站' : '設定氣象測站' }}</h2>
        <button type="button" class="ui-btn ui-btn--ghost" aria-label="關閉" @click="dialog?.close()">✕</button>
      </div>
      <p v-if="current" class="muted">目前：{{ current.station_name }}（{{ current.station_id }}）{{ place(current) }}，{{ formatTime(current.since) }} 起</p>

      <p v-if="loadError" class="ui-note ui-note--error" role="alert">{{ loadError }}</p>
      <p v-else-if="!options.length" class="muted">{{ loadingList ? '正在向氣象署讀取測站清單…' : '' }}</p>
      <template v-else>
        <div class="ui-field">
          <label for="st-county">縣市</label>
          <select id="st-county" v-model="county" class="ui-select ui-select--sm">
            <option v-for="c in counties" :key="c" :value="c">{{ c }}</option>
          </select>
        </div>
        <fieldset class="list">
          <legend class="ui-legend">測站</legend>
          <label v-for="s in inCounty" :key="s.id" class="option" :class="{ on: picked === s.id }">
            <input v-model="picked" type="radio" name="st-station" :value="s.id" />
            <span class="name">{{ s.name }} <span class="muted">· {{ s.town }}</span></span>
            <span class="tags muted small">{{ tags(s) }}</span>
            <span class="mono muted small">{{ s.id }}</span>
          </label>
        </fieldset>
        <div class="ui-note">從現在起改存新測站的資料。之前存的資料保留，CSV 和以前的晾衣紀錄仍用當時的測站，不會改掉。</div>
      </template>

      <p v-if="saveError" class="ui-note ui-note--error" role="alert">{{ saveError }}</p>
      <div class="st-foot">
        <button type="button" class="ui-btn" @click="dialog?.close()">取消</button>
        <button type="submit" class="ui-btn ui-btn--primary" :disabled="!picked || picked === current?.station_id || saving">{{ saving ? '儲存中…' : current ? '確定更換' : '確定' }}</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
// Picks the site's one fixed CWA station. Saved on the server only when confirmed; the old station's
// data stays as it is.
import { computed, ref, watch } from 'vue';
import { changeStation, fetchStations, type StationOption, type WeatherStation } from '../../composables/useOutdoorWeather';
import { formatTime } from '../../utils/format';

const props = defineProps<{ current: WeatherStation | null }>();
const emit = defineEmits<{ changed: [] }>();

const dialog = ref<HTMLDialogElement | null>(null);
const options = ref<StationOption[]>([]);
const loadingList = ref(false);
const loadError = ref('');
const county = ref('');
const picked = ref('');
const saving = ref(false);
const saveError = ref('');

const counties = computed(() => [...new Set(options.value.map((s) => s.county))]);
const inCounty = computed(() => options.value.filter((s) => s.county === county.value));
const place = (s: WeatherStation) => (s.county || s.town ? ` · ${s.county ?? ''}${s.town ?? ''}` : '');
const tags = (s: StationOption) => [s.has_weather ? '' : '沒有天氣描述', s.has_sunshine ? '' : '沒有日照', s.has_rain ? '' : '沒有雨量'].filter(Boolean).join('、');

// Picking another county selects its first station, so the radio list never shows nothing chosen.
watch(county, (value) => {
  if (!inCounty.value.some((s) => s.id === picked.value)) picked.value = options.value.find((s) => s.county === value)?.id ?? '';
});

async function open() {
  saveError.value = '';
  dialog.value?.showModal();
  if (options.value.length) { selectCurrent(); return; }
  loadingList.value = true; loadError.value = '';
  try {
    options.value = await fetchStations();
    selectCurrent();
  } catch (error) {
    loadError.value = `測站清單讀取失敗：${(error as Error).message}`;
  } finally { loadingList.value = false; }
}
function selectCurrent() {
  const known = options.value.find((s) => s.id === props.current?.station_id);
  county.value = known?.county ?? props.current?.county ?? counties.value[0] ?? '';
  picked.value = known?.id ?? inCounty.value[0]?.id ?? '';
}

async function submit() {
  if (!picked.value || picked.value === props.current?.station_id || saving.value) return;
  saving.value = true; saveError.value = '';
  try {
    await changeStation(picked.value);
    emit('changed');
    dialog.value?.close();
  } catch (error) {
    saveError.value = `沒有更改：${(error as Error).message}`;
  } finally { saving.value = false; }
}
function onClose() { saveError.value = ''; }
// A click on the backdrop lands on the <dialog> element itself.
function onBackdrop(event: MouseEvent) { if (event.target === dialog.value) dialog.value?.close(); }

defineExpose({ open });
</script>

<style scoped>
.st { width: min(560px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); margin: auto; padding: 0; border: 1px solid var(--bd2); border-radius: 20px; background: var(--sf); color: var(--tx); }
.st::backdrop { background: rgb(0 0 0 / 0.6); }
.st-body { display: flex; flex-direction: column; gap: 18px; padding: 28px; }
.st-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.st-head h2 { font-size: 1.375rem; }
.list { margin: 0; padding: 0; border: 0; display: flex; flex-direction: column; gap: 6px; max-height: 300px; overflow-y: auto; }
.list legend { margin-bottom: 6px; }
.option { display: grid; grid-template-columns: 20px minmax(0, 1fr) auto auto; align-items: center; gap: 12px; min-height: 48px; padding: 6px 14px; border: 1px solid var(--bd); border-radius: 10px; cursor: pointer; }
.option.on { border-color: var(--ac); background: var(--sf2); }
.option input { width: 18px; height: 18px; margin: 0; accent-color: var(--ac); }
.small { font-size: 0.8125rem; }
.st-foot { display: flex; justify-content: flex-end; gap: 10px; }
@media (max-width: 560px) {
  .st-body { padding: 20px; }
  .option { grid-template-columns: 20px minmax(0, 1fr) auto; }
  .option .tags { display: none; }
}
</style>
