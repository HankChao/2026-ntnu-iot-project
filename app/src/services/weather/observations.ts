// Stored observations: which station counts at a time, and pairing clip readings with the outdoor
// values for the CSV. Pure, except storedForHistory which reads weather_obs.
import {
  WEATHER_FIELDS, storedWeather, type StationSetting, type StoredWeather, type WeatherField,
} from '../../db/repositories/weather.repo';

/** The station in force at `time`. Before the first setting the first station counts (e.g. older CODiS imports). */
export function stationAt(history: StationSetting[], time: number): StationSetting | null {
  let found: StationSetting | null = history[0] ?? null;
  for (const setting of history) {
    if (new Date(setting.since).getTime() <= time) found = setting; else break;
  }
  return found;
}

/** Only the rows of the station that was in force when each was observed. Pure. */
export function rowsOfHistory<T extends { station_id: string; observed_at: Date | string }>(rows: T[], history: StationSetting[]): T[] {
  return rows.filter((row) => stationAt(history, new Date(row.observed_at).getTime())?.station_id === row.station_id);
}

/** Stored observations over [start, end], each from the station in force at its time. */
export async function storedForHistory(history: StationSetting[], start: Date, end: Date): Promise<StoredWeather[]> {
  const ids = [...new Set(history.map((setting) => setting.station_id))];
  return rowsOfHistory(await storedWeather(ids, start, end), history);
}

// ===== Pairing clip readings with the outdoor observations (CSV) =====
// Each value is taken from the latest row at or before the clip reading that has that value,
// as long as it is not older than its dataset's interval allows (otherwise the cell stays blank).
export const OUTDOOR_MAX_AGE_MS: Record<string, number> = {
  'O-A0003-001': 20 * 60000,
  'O-A0002-001': 20 * 60000,
  'O-A0001-001': 70 * 60000,
  CODiS: 70 * 60000,
};
const DEFAULT_MAX_AGE_MS = 70 * 60000;
export const OUTDOOR_LOOKBACK_MS = Math.max(...Object.values(OUTDOOR_MAX_AGE_MS), DEFAULT_MAX_AGE_MS);
export type OutdoorValues = Partial<Record<WeatherField, number | null>>;

/** rows and observations must both be in time order. Writes row.outdoor. */
export function attachOutdoor<T extends { timestamp: Date | string; outdoor?: OutdoorValues }>(
  rows: T[], observations: Array<Pick<StoredWeather, 'dataset' | 'observed_at'> & Partial<Record<WeatherField, number | null>>>,
): T[] {
  const latest = new Map<WeatherField, { value: number; at: number; maxAge: number }>();
  let next = 0;
  for (const row of rows) {
    const time = new Date(row.timestamp).getTime();
    while (next < observations.length && new Date(observations[next]!.observed_at).getTime() <= time) {
      const observation = observations[next++]!;
      const at = new Date(observation.observed_at).getTime();
      const maxAge = OUTDOOR_MAX_AGE_MS[observation.dataset] ?? DEFAULT_MAX_AGE_MS;
      for (const field of WEATHER_FIELDS) {
        const value = observation[field];
        if (value != null && Number.isFinite(Number(value))) latest.set(field, { value: Number(value), at, maxAge });
      }
    }
    const outdoor: OutdoorValues = {};
    for (const field of WEATHER_FIELDS) {
      const entry = latest.get(field);
      outdoor[field] = entry && time - entry.at <= entry.maxAge ? Math.round(entry.value * 100) / 100 : null;
    }
    row.outdoor = outdoor;
  }
  return rows;
}
