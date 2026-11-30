// The time x axis shared by the sensor charts (RawCharts) and the weather chart: a fixed window,
// with round ticks (10:00, 12:00 …, or Taipei midnights over several days).
import type { ChartOptions } from 'chart.js';

type Scale = NonNullable<ChartOptions<'line'>['scales']>[string];

const DAY = 24 * 60 * 60000;
// Round tick spacing (whole minutes/hours/days) so labels read 10:00, 12:00 … rather than 10:26.
const TICK_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 240, 360, 720, 1440].map((m) => m * 60000);
// Tick positions on a step from Taipei midnight, so day ticks land on 00:00 local time.
const TAIPEI_OFFSET = 8 * 60 * 60000;
const tickStep = (spanMs: number) => TICK_STEPS.find((step) => spanMs / step <= 7) ?? TICK_STEPS[TICK_STEPS.length - 1];

export function timeTick(value: number, spanMs: number): string {
  // Several days: dates only (ticks fall on Taipei midnight).
  if (spanMs > 3 * DAY) return new Date(value).toLocaleDateString('zh-TW', { timeZone: 'Asia/Taipei', month: 'numeric', day: 'numeric' });
  const long = spanMs > 6 * 60 * 60000;
  return new Date(value).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', hour12: false,
    ...(long ? { month: 'numeric', day: 'numeric' } : {}), hour: '2-digit', minute: '2-digit', ...(long ? {} : { second: '2-digit' }) });
}

/** Linear x scale over [start, end] (epoch ms); the axis shows the whole window even when data covers part of it. */
export function timeAxis(start: Date, end: Date, colors: { mu: string; bd: string }): Scale {
  const span = end.getTime() - start.getTime();
  return {
    type: 'linear', min: start.getTime(), max: end.getTime(),
    afterBuildTicks: (axis) => {
      const step = tickStep(span);
      const first = Math.ceil((start.getTime() + TAIPEI_OFFSET) / step) * step - TAIPEI_OFFSET;
      const ticks = [];
      for (let t = first; t <= end.getTime() && ticks.length < 12; t += step) ticks.push({ value: t });
      axis.ticks = ticks;
    },
    ticks: { color: colors.mu, callback: (value) => timeTick(Number(value), span) },
    grid: { display: false },
    border: { color: colors.bd },
  };
}
