<template>
  <section class="panel panel--sm wx-chart" :aria-labelledby="titleId">
    <div class="head">
      <div class="title">
        <h2 :id="titleId">{{ title }}</h2>
        <span class="muted small">{{ subtitle }}</span>
      </div>
      <div class="controls">
        <label class="control">項目
          <select v-model="field" class="ui-select ui-select--sm">
            <option v-for="f in FIELDS" :key="f.key" :value="f.key">{{ f.label }}</option>
          </select>
        </label>
        <label v-if="!range" class="control">範圍
          <select v-model="span" class="ui-select ui-select--sm">
            <option v-for="r in SPANS" :key="r.ms" :value="r.ms">{{ r.label }}</option>
          </select>
        </label>
      </div>
    </div>
    <p v-if="error" class="ui-note ui-note--error" role="alert">{{ error }}</p>
    <div v-else-if="!points.length" class="empty muted">{{ loading ? '正在讀取戶外觀測…' : emptyText }}</div>
    <div v-else class="chart">
      <Line :data="chartData" :options="chartOptions" />
    </div>
    <span v-if="note" class="muted small">{{ note }}</span>
  </section>
</template>

<script setup lang="ts">
import '../../utils/chartTheme';
// Stored outdoor observations of the fixed CWA station over a window, one field at a time.
// With `range` the window is fixed (a drying record); without it the viewer picks 24 h / 3 d / 7 d up to now.
import { computed, onUnmounted, ref, watch } from 'vue';
import { Line } from 'vue-chartjs';
import { Chart as ChartJS, LinearScale, PointElement, LineElement, Tooltip, type ChartOptions } from 'chart.js';
import { useTheme } from '../../composables/useTheme';
import { fetchStoredWeather, type StoredField, type StoredRecord, type WeatherStation } from '../../composables/useOutdoorWeather';
import { formatTime } from '../../utils/format';
import { timeAxis } from '../../utils/timeAxis';

ChartJS.register(LinearScale, PointElement, LineElement, Tooltip);

const props = withDefaults(defineProps<{
  title?: string;
  range?: { start: Date; end: Date } | null;
  note?: string;
}>(), { title: '過去觀測', range: null, note: '' });

const { palette } = useTheme();
const titleId = `wx-chart-${Math.random().toString(36).slice(2, 8)}`;

type Color = 'temp' | 'humi' | 'm1' | 'ac' | 'wa';
const FIELDS: { key: StoredField; label: string; unit: string; digits: number; color: Color; zero: boolean }[] = [
  { key: 'temp', label: '氣溫', unit: '°C', digits: 1, color: 'temp', zero: false },
  { key: 'hum', label: '濕度', unit: '%', digits: 0, color: 'humi', zero: false },
  { key: 'wind_speed', label: '風速', unit: 'm/s', digits: 1, color: 'm1', zero: true },
  { key: 'rain_1h_mm', label: '近 1 小時雨量', unit: 'mm', digits: 1, color: 'ac', zero: true },
  { key: 'sunshine_h', label: '日照（今日累計）', unit: '小時', digits: 1, color: 'wa', zero: true },
];
const HOUR = 60 * 60000;
const SPANS = [{ ms: 24 * HOUR, label: '24 小時' }, { ms: 72 * HOUR, label: '3 天' }, { ms: 168 * HOUR, label: '7 天' }];

const field = ref<StoredField>('temp');
const span = ref(SPANS[0].ms);
const now = ref(Date.now());
const window_ = computed(() => props.range ?? { start: new Date(now.value - span.value), end: new Date(now.value) });

const records = ref<StoredRecord[]>([]);
const stations = ref<WeatherStation[]>([]);
const loading = ref(false);
const error = ref('');
let requestId = 0;

async function load() {
  const id = ++requestId;
  const { start, end } = window_.value;
  loading.value = true;
  try {
    const data = await fetchStoredWeather(start, end);
    if (id !== requestId) return;
    records.value = data.records; stations.value = data.stations; error.value = '';
  } catch (err) {
    if (id !== requestId) return;
    records.value = []; error.value = `戶外觀測讀取失敗：${(err as Error).message}`;
  } finally {
    if (id === requestId) loading.value = false;
  }
}

watch(() => [window_.value.start.getTime(), window_.value.end.getTime()], () => { void load(); }, { immediate: true });
// The free window follows the clock (the poller stores every 5 minutes).
const timer = setInterval(() => { if (!props.range) now.value = Date.now(); }, 5 * 60000);
onUnmounted(() => clearInterval(timer));

const meta = computed(() => FIELDS.find((f) => f.key === field.value)!);
// The same time can come from two datasets (O-A0003 every 10 min, O-A0001 hourly); keep the better one.
const RANK: Record<string, number> = { 'O-A0003-001': 0, 'O-A0002-001': 1, 'O-A0001-001': 2, CODiS: 3 };
const points = computed(() => {
  const byTime = new Map<number, { y: number; rank: number }>();
  for (const record of records.value) {
    const y = record[field.value];
    if (y == null) continue;
    const x = new Date(record.observed_at).getTime();
    const rank = RANK[record.dataset] ?? 9;
    const known = byTime.get(x);
    if (!known || rank < known.rank) byTime.set(x, { y, rank });
  }
  const sorted = [...byTime.entries()].sort((a, b) => a[0] - b[0]);
  const out: { x: number; y: number | null }[] = [];
  let previous: number | undefined;
  // Break the line where nothing was stored for over 75 minutes (hourly data still joins up).
  for (const [x, { y }] of sorted) {
    if (previous !== undefined && x - previous > 75 * 60000) out.push({ x: previous + 1, y: null });
    out.push({ x, y });
    previous = x;
  }
  return out;
});

const subtitle = computed(() => {
  const { start, end } = window_.value;
  const used = stations.value.filter((s, i) => {
    const from = new Date(s.since).getTime();
    const to = i + 1 < stations.value.length ? new Date(stations.value[i + 1].since).getTime() : Infinity;
    return (i === 0 || from < end.getTime()) && to > start.getTime();
  });
  const names = used.map((s) => `${s.station_name}（${s.station_id}）`).join('→');
  return `${names || '尚未設定測站'} · ${meta.value.label}（${meta.value.unit}）`;
});
const emptyText = computed(() => stations.value.length ? '這段時間沒有存到這一項的觀測。' : '還沒設定氣象測站，所以沒有存下來的觀測。');

const format = (value: number) => `${value.toFixed(meta.value.digits)} ${meta.value.unit}`;
const chartData = computed(() => {
  const color = palette.value[meta.value.color];
  return { datasets: [{ label: meta.value.label, data: points.value, borderColor: color, backgroundColor: color, borderWidth: 2,
    pointRadius: points.value.length === 1 ? 3 : 0, pointHitRadius: 8, spanGaps: false, tension: 0 }] };
});
const chartOptions = computed<ChartOptions<'line'>>(() => {
  const p = palette.value;
  const { start, end } = window_.value;
  return {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: 'nearest', intersect: false },
    plugins: { legend: { display: false }, tooltip: { backgroundColor: p.tooltip, callbacks: {
      title: (items) => items.length && items[0].parsed.x != null ? formatTime(items[0].parsed.x) : '',
      label: (item) => item.parsed.y == null ? '' : `${meta.value.label} ${format(item.parsed.y)}`,
    } } },
    scales: {
      x: timeAxis(start, end, p),
      y: { beginAtZero: meta.value.zero, title: { display: true, text: `${meta.value.label}（${meta.value.unit}）`, color: p.mu },
        ticks: { color: p.mu }, grid: { color: p.grid }, border: { color: p.bd } },
    },
  };
});
</script>

<style scoped>
.head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
.title { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; min-width: 0; }
.controls { display: flex; flex-wrap: wrap; gap: 10px; }
.control { display: flex; align-items: center; gap: 8px; font-size: 0.9375rem; color: var(--mu); }
.chart { height: 220px; }
.empty { height: 120px; display: grid; place-items: center; border: 1px dashed var(--bd2); border-radius: 12px; text-align: center; padding: 0 16px; }
.small { font-size: 0.875rem; }
</style>
