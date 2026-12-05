<template>
  <section class="panel panel--sm">
    <div class="head">
      <h2>即時預測</h2>
      <span class="muted small">{{ summary }}</span>
    </div>
    <template v-if="prediction.curve">
      <div class="legend">
        <span><i class="sw solid"></i>濾波後的重量</span>
        <span><i class="sw dash"></i>預測（{{ curveTime }}）</span>
      </div>
      <div class="chart"><Line :data="weightData" :options="weightOptions" /></div>
      <p class="muted small">{{ sourceLabel(prediction.curve.method) }}由重量估計目前的水分與乾燥速度，虛線是最後一次預測之後的重量，降到乾平台就是預計乾燥時間。原始重量在下方的感測曲線。</p>
    </template>
    <p v-else class="muted small">這次晾衣沒有重量曲線預測（新衣物沒量乾重時用模型估算，只有預計乾燥時間）。</p>

    <template v-if="prediction.history.length">
      <h3>預計乾燥時間的變化</h3>
      <div class="chart chart--sm"><Line :data="etaData" :options="etaOptions" /></div>
      <p class="muted small">每分鐘一點：實線是網站顯示的預測，淡色是只存不顯示的比較方法。{{ actualDryAt ? '水平虛線是實際收衣時間。' : '' }}</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { Line } from 'vue-chartjs';
import { Chart as ChartJS, LinearScale, PointElement, LineElement, Tooltip, type ChartDataset, type ChartOptions } from 'chart.js';
import { useTheme } from '../../composables/useTheme';
import { sourceLabel, type SessionPrediction } from '../../composables/usePrediction';
import { clock, formatTime, monthDay } from '../../utils/format';
import { formatGram } from '../../utils/weight';
import { timeAxis, timeTick } from '../../utils/timeAxis';

ChartJS.register(LinearScale, PointElement, LineElement, Tooltip);

const props = defineProps<{ prediction: SessionPrediction; startedAt: number; end: number; actualDryAt: number | null }>();
const { palette } = useTheme();
const H = 3600000;

const shown = computed(() => props.prediction.history.filter((p) => p.shown));
const summary = computed(() => {
  const last = shown.value[shown.value.length - 1];
  return last ? `最後一次：${sourceLabel(last.method)}，預計 ${monthDay(last.etaAt)} ${clock(last.etaAt)}` : '';
});
const curveTime = computed(() => props.prediction.curve ? clock(props.prediction.curve.at) : '');

// ---------------------------------------------------------------- weight
const toPoints = (ts: number[], ws: number[]) => ts.map((t, i) => ({ x: props.startedAt + Math.max(0, t) * H, y: ws[i] }));
const weightRange = computed(() => {
  const c = props.prediction.curve!;
  const last = c.futureT.length ? props.startedAt + c.futureT[c.futureT.length - 1] * H : props.end;
  return { start: new Date(props.startedAt), end: new Date(Math.max(props.end, last, props.startedAt + 60000)) };
});
const weightData = computed(() => {
  const c = props.prediction.curve!;
  const p = palette.value;
  return { datasets: [
    { label: '濾波後的重量', data: toPoints(c.pastT, c.pastW), borderColor: p.ac, backgroundColor: p.ac, borderWidth: 2, pointRadius: 0, pointHitRadius: 6, tension: 0 },
    { label: '預測', data: toPoints(c.futureT, c.futureW), borderColor: p.wa, backgroundColor: p.wa, borderWidth: 2, borderDash: [6, 4], pointRadius: 0, pointHitRadius: 6, tension: 0 },
  ] };
});
const weightOptions = computed<ChartOptions<'line'>>(() => {
  const p = palette.value;
  return {
    responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'nearest', intersect: false },
    plugins: { legend: { display: false }, tooltip: { backgroundColor: p.tooltip, callbacks: {
      title: (items) => items.length && items[0].parsed.x != null ? formatTime(items[0].parsed.x) : '',
      label: (item) => item.parsed.y == null ? '' : `${item.dataset.label} ${formatGram(item.parsed.y)}`,
    } } },
    scales: {
      x: timeAxis(weightRange.value.start, weightRange.value.end, p),
      y: { title: { display: true, text: '重量（g）', color: p.mu }, ticks: { color: p.mu, callback: (v) => formatGram(Number(v)) }, grid: { color: p.grid }, border: { color: p.bd } },
    },
  };
});

// ---------------------------------------------------------------- ETA history
const etaData = computed(() => {
  const p = palette.value;
  const byMethod = new Map<string, { x: number; y: number }[]>();
  for (const point of props.prediction.history.filter((h) => !h.shown)) {
    const list = byMethod.get(point.method) ?? [];
    list.push({ x: point.at, y: point.etaAt });
    byMethod.set(point.method, list);
  }
  const datasets: ChartDataset<'line', { x: number; y: number }[]>[] = [
    { label: '顯示的預測', data: shown.value.map((h) => ({ x: h.at, y: h.etaAt })), borderColor: p.ac, backgroundColor: p.ac, borderWidth: 2, pointRadius: 0, pointHitRadius: 6, tension: 0 },
    ...[...byMethod].map(([method, data]) => ({ label: `${sourceLabel(method)}（比較）`, data, borderColor: p.mu, backgroundColor: p.mu, borderWidth: 1.5, pointRadius: 0, pointHitRadius: 6, tension: 0 })),
  ];
  if (props.actualDryAt) {
    const xs = props.prediction.history.map((h) => h.at);
    datasets.push({ label: '實際收衣', data: [{ x: Math.min(...xs), y: props.actualDryAt }, { x: Math.max(...xs), y: props.actualDryAt }],
      borderColor: p.wa, backgroundColor: p.wa, borderWidth: 1.5, borderDash: [4, 4], pointRadius: 0, tension: 0 });
  }
  return { datasets };
});
const etaOptions = computed<ChartOptions<'line'>>(() => {
  const p = palette.value;
  const xs = props.prediction.history.map((h) => h.at);
  const start = Math.min(...xs), end = Math.max(...xs, start + 60000);
  const ys = props.prediction.history.map((h) => h.etaAt).concat(props.actualDryAt ? [props.actualDryAt] : []);
  const span = Math.max(...ys) - Math.min(...ys);
  return {
    responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'nearest', intersect: false },
    plugins: { legend: { display: false }, tooltip: { backgroundColor: p.tooltip, callbacks: {
      title: (items) => items.length && items[0].parsed.x != null ? `${formatTime(items[0].parsed.x)} 的預測` : '',
      label: (item) => item.parsed.y == null ? '' : `${item.dataset.label}：${monthDay(item.parsed.y)} ${clock(item.parsed.y)}`,
    } } },
    scales: {
      x: timeAxis(new Date(start), new Date(end), p),
      y: { title: { display: true, text: '預計乾燥', color: p.mu }, ticks: { color: p.mu, callback: (v) => timeTick(Number(v), Math.max(span, 7 * H)) },
        grid: { color: p.grid }, border: { color: p.bd } },
    },
  };
});
</script>

<style scoped>
.head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
h3 { font-size: 1rem; margin-top: 8px; }
.legend { display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 0.875rem; color: var(--tx2); }
.legend span { display: inline-flex; align-items: center; gap: 8px; }
.sw { display: inline-block; width: 22px; height: 0; }
.sw.solid { border-top: 3px solid var(--ac); }
.sw.dash { border-top: 3px dashed var(--wa); }
.chart { height: 220px; }
.chart--sm { height: 160px; }
.small { font-size: 0.875rem; }
</style>
