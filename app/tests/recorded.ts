// The recorded drying days in clothes_predict/data, for the dryness detection tests.
import { readFileSync } from 'node:fs';
import type { RawReading } from '../src/services/clothes/dryDetection';

const DATA = new URL('../../clothes_predict/data/', import.meta.url);
export const TARE = 105_836, CPG = 393.2;                    // data.TARE_COUNT, data.COUNTS_PER_GRAM
export const OLD_DIVIDER = { since: '2026-01-01T00:00:00+08:00', divider_ohm: 100_000, open_count: 25_800 };
export const NEW_DIVIDER = { since: '2026-11-21T00:00:00+08:00', divider_ohm: 1_000_000, open_count: 22_740 };

// "2026-11-14 01:44:00.123" in Taipei time → ms.
export const taipei = (s: string) => Date.parse(`${s.replace(' ', 'T')}+08:00`);
export const minuteLabel = (ms: number) => new Date(ms + 8 * 3_600_000).toISOString().slice(0, 16).replace('T', ' ');

const cache = new Map<string, RawReading[]>();
export function readings(file: string): RawReading[] {
  if (!cache.has(file)) {
    const [head, ...lines] = readFileSync(new URL(file, DATA), 'utf8').replace(/^\uFEFF/, '').trim().split(/\r?\n/);
    const col = head.split(',');
    const at = (name: string) => col.indexOf(name);
    const num = (v: string | undefined) => (v === undefined || v === '' ? null : Number(v));
    cache.set(file, lines.map((line) => {
      const f = line.split(',');
      return { time: taipei(f[at('time_taipei')]), hx711_raw: num(f[at('hx711_raw')]), ads1115_raw: num(f[at('ads1115_raw')]), touch_raw: num(f[at('touch_raw')]) };
    }).sort((a, b) => a.time - b.time));
  }
  return cache.get(file)!;
}
