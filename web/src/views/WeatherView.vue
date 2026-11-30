<template>
  <div class="page">
    <div class="page-head">
      <div class="head-text">
        <h1>戶外天氣</h1>
        <span v-if="station" class="muted">{{ station.station_name }}測站（<span class="mono">{{ station.station_id }}</span>）{{ placeText }}{{ observedText }}</span>
        <span v-else-if="loaded && !error" class="muted">還沒設定氣象測站</span>
      </div>
      <button type="button" class="ui-btn" @click="dialog?.open()">{{ station ? '更改測站' : '設定測站' }}</button>
    </div>

    <p v-if="error" class="ui-note ui-note--error" role="alert">{{ error }}</p>
    <section v-else-if="loaded && !station" class="panel">
      <h2>先選一個氣象測站</h2>
      <p class="muted">選好之後，伺服器會存這個測站的觀測（氣象署約每 10 分鐘一筆），配到衣夾的 CSV 和晾衣紀錄；預報用測站所在的行政區。</p>
      <div><button type="button" class="ui-btn ui-btn--primary" @click="dialog?.open()">選擇測站</button></div>
    </section>

    <template v-if="station">
      <section class="panel" aria-labelledby="now-title">
        <h2 id="now-title">目前觀測</h2>
        <div class="now">
          <div class="now-main">
            <WeatherIcon :category="nowCategory" :size="152" />
            <strong class="now-text">{{ nowText }}</strong>
            <span class="muted">{{ rainNowText }}</span>
          </div>
          <div class="now-grid">
            <div v-for="tile in tiles" :key="tile.label" class="tile">
              <span class="muted">{{ tile.label }}</span>
              <span class="tile-value num">{{ tile.value }}<small> {{ tile.unit }}</small></span>
              <span class="muted small tile-sub">{{ tile.sub }}</span>
            </div>
          </div>
        </div>
      </section>

      <section class="panel" aria-labelledby="fc-title">
        <div class="section-head">
          <h2 id="fc-title">{{ station.town ?? '' }}預報 · 逐 3 小時</h2>
          <span class="muted small">中央氣象署鄉鎮預報{{ forecastUpdatedText }}</span>
        </div>
        <p v-if="forecastError" class="ui-note ui-note--error" role="alert">預報暫時無法取得：{{ forecastError }}</p>
        <template v-else-if="slots.length">
          <div v-if="rainSummary" class="ui-note rain-note" role="status">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3 2 21h20L12 3Z" stroke="var(--wa)" stroke-width="2" stroke-linejoin="round" /><path d="M12 10v5M12 18h.01" stroke="var(--wa)" stroke-width="2" stroke-linecap="round" /></svg>
            <span>{{ rainSummary }}<strong class="wa-tx">不建議晾在戶外</strong></span>
          </div>
          <ForecastChart :slots="slots" :wet-pop="WET_POP" />
        </template>
        <p v-else class="muted">{{ loading ? '正在讀取預報…' : '沒有預報資料' }}</p>
      </section>

      <WeatherChart title="過去觀測" />
    </template>

    <footer class="source muted small">
      <span>資料來源：交通部中央氣象署 Open Data</span>
      <span>觀測約每 10 分鐘一筆 · 預報每 30 分鐘更新 · 降雨機率 {{ WET_POP }}% 以上標示為不建議晾</span>
    </footer>

    <StationDialog ref="dialog" :current="station" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import ForecastChart from '../components/weather/ForecastChart.vue';
import StationDialog from '../components/weather/StationDialog.vue';
import WeatherChart from '../components/weather/WeatherChart.vue';
import WeatherIcon from '../components/weather/WeatherIcon.vue';
import { useOutdoorWeather, type ForecastSlot } from '../composables/useOutdoorWeather';
import { clock, monthDay } from '../utils/format';
import { CATEGORY_LABEL, forecastCategory, observedCategory } from '../utils/weatherIcon';

const { station, current, forecast, forecastError, forecastUpdatedAt, loaded, loading, error } = useOutdoorWeather();
const dialog = ref<InstanceType<typeof StationDialog> | null>(null);

// A slot whose rain probability reaches this is marked "don't hang outside".
const WET_POP = 50;

const display = (value: number | null | undefined, digits = 1) => (value == null ? '—' : value.toFixed(digits));
const placeText = computed(() => (station.value?.county || station.value?.town ? ` · ${station.value.county ?? ''}${station.value.town ?? ''}` : ''));
const observedText = computed(() => (current.value?.observed_at ? ` · ${clock(new Date(current.value.observed_at))} 觀測` : ''));
const forecastUpdatedText = computed(() => (forecastUpdatedAt.value ? ` · ${clock(forecastUpdatedAt.value)} 取得` : ''));

const nowSlot = computed(() => forecast.value.find((slot) => Date.parse(slot.start) <= Date.now() && Date.now() < Date.parse(slot.end)) ?? forecast.value[0] ?? null);
const nowCategory = computed(() => observedCategory(current.value?.weather, nowSlot.value));
// The station's own words; stations without a weather description show the forecast's category.
const nowText = computed(() => current.value?.weather ?? (nowCategory.value ? `${CATEGORY_LABEL[nowCategory.value]}（預報）` : '—'));
const rainNowText = computed(() => {
  const rain = current.value?.rain_1h_mm;
  if (rain == null) return '這個測站沒有雨量計';
  return rain > 0 ? `近 1 小時下了 ${rain.toFixed(1)} mm 的雨` : '近 1 小時沒有下雨';
});

const tiles = computed(() => {
  const c = current.value;
  return [
    { label: '氣溫', value: display(c?.temp), unit: '°C', sub: '' },
    { label: '相對濕度', value: display(c?.hum, 0), unit: '%', sub: '' },
    { label: '風速', value: display(c?.wind_speed), unit: 'm/s', sub: '10 分鐘平均' },
    { label: '近 1 小時雨量', value: display(c?.rain_1h_mm), unit: 'mm', sub: c?.rain_day_mm == null ? '' : `今日累積 ${c.rain_day_mm.toFixed(1)} mm` },
    { label: '日照', value: display(c?.sunshine_h), unit: '小時', sub: '今日累計' },
  ];
});

type Slot = ForecastSlot & { day: string; time: string; wet: boolean; category: ReturnType<typeof forecastCategory> };
const slots = computed<Slot[]>(() => forecast.value.map((slot, i) => {
  const start = new Date(slot.start);
  const time = clock(start);
  const weekday = start.toLocaleDateString('zh-TW', { timeZone: 'Asia/Taipei', weekday: 'short' });
  return {
    ...slot, time,
    day: i === 0 || time === '00:00' ? `${monthDay(start)} ${weekday}` : '',
    wet: (slot.rain_probability ?? 0) >= WET_POP,
    category: forecastCategory(slot.weather_code, slot.weather),
  };
}));
// Runs of wet slots, e.g. "12/01 03:00–09:00、12/02 06:00–12:00 降雨機率 50% 以上，"
const rainSummary = computed(() => {
  const runs: { start: string; end: string }[] = [];
  let open: { start: string; end: string } | null = null;
  for (const slot of slots.value) {
    if (!slot.wet) { open = null; continue; }
    if (open) open.end = slot.end;
    else { open = { start: slot.start, end: slot.end }; runs.push(open); }
  }
  if (!runs.length) return '';
  const label = (start: string, end: string) => `${monthDay(new Date(start))} ${clock(new Date(start))}–${clock(new Date(end))}`;
  return `${runs.map((run) => label(run.start, run.end)).join('、')} 降雨機率 ${WET_POP}% 以上，`;
});
</script>

<style scoped>
.head-text { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.section-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 8px; }
.now { display: flex; flex-wrap: wrap; align-items: center; gap: 32px 48px; }
.now-main { flex: 1 1 280px; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 10px; text-align: center; }
.now-text { font-size: 2.5rem; font-weight: 900; line-height: 1.2; }
.now-grid { flex: 2 1 520px; min-width: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.tile { padding: 18px 20px; border-radius: 14px; background: var(--sf2); display: flex; flex-direction: column; gap: 2px; }
.tile-value { font-size: 2rem; font-weight: 700; line-height: 1.3; }
.tile-value small { font-size: 1.0625rem; font-weight: 500; color: var(--mu); }
.tile-sub { min-height: 1.3em; }
.rain-note svg { flex: 0 0 auto; }
.source { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
.small { font-size: 0.875rem; }
</style>
