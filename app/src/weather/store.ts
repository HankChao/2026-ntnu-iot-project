import { dbClient } from '../db/client';

// ==============================================================================
// weather_obs：存下來的氣象署觀測，給訓練（CSV）和圖表用。
// 時間 observed_at 是氣象署給的觀測時間；fetched_at 是後端抓到的時間。
// dataset：O-A0001-001／O-A0002-001／O-A0003-001（poller 抓的），CODiS（scripts/import-codis.ts 匯入的歷史逐時資料）
// 只存晾衣用得到的欄位；風向、氣壓、陣風、紫外線、10 分鐘雨量和原始 JSON 都不存。
//
// weather_stations：全站固定的一個觀測站，換站時新增一筆（since = 換站時間），舊資料仍配當時的測站。
// ==============================================================================

export const weatherState = { schemaReady: false };

export async function ensureWeatherSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new Error('Database unavailable');
  const sql = dbClient.sql;
  await sql`
    CREATE TABLE IF NOT EXISTS weather_obs (
      id BIGSERIAL PRIMARY KEY,
      dataset TEXT NOT NULL,
      station_id TEXT NOT NULL,
      station_name TEXT NOT NULL,
      observed_at TIMESTAMPTZ NOT NULL,
      fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      temp DOUBLE PRECISION,
      hum DOUBLE PRECISION,
      wind_speed DOUBLE PRECISION,
      rain_1h_mm DOUBLE PRECISION,
      rain_day_mm DOUBLE PRECISION,
      sunshine_h DOUBLE PRECISION,
      sunshine_1h_h DOUBLE PRECISION,
      radiation_1h_mj DOUBLE PRECISION,
      weather TEXT,
      UNIQUE (dataset, station_id, observed_at)
    )`;
  // Columns of the first version that are no longer stored.
  for (const column of ['wind_dir', 'gust', 'pressure', 'rain_10min_mm', 'uv', 'raw']) {
    await sql.unsafe(`ALTER TABLE weather_obs DROP COLUMN IF EXISTS ${column}`);
  }
  await sql`CREATE INDEX IF NOT EXISTS weather_obs_station_time_idx ON weather_obs (station_id, observed_at)`;
  await sql`
    CREATE TABLE IF NOT EXISTS weather_stations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      station_id TEXT NOT NULL,
      station_name TEXT NOT NULL,
      county TEXT,
      town TEXT,
      since TIMESTAMPTZ NOT NULL UNIQUE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  // A database that stored observations before the station became a setting keeps using that station.
  const [{ count }] = await sql`SELECT count(*)::int AS count FROM weather_stations`;
  if (count === 0) {
    const first = await sql`
      SELECT station_id, station_name, observed_at FROM weather_obs WHERE dataset <> 'O-A0002-001'
      ORDER BY observed_at LIMIT 1`;
    if (first.length) {
      await sql`
        INSERT INTO weather_stations (station_id, station_name, since)
        VALUES (${first[0].station_id}, ${first[0].station_name}, ${first[0].observed_at}) ON CONFLICT DO NOTHING`;
    }
  }
  weatherState.schemaReady = true;
}

function database() {
  if (!dbClient.isConnected() || !weatherState.schemaReady) throw new Error('Weather database unavailable');
  return dbClient.sql;
}

// ===== The fixed station and its history =====
export interface StationSetting { id?: string; station_id: string; station_name: string; county: string | null; town: string | null; since: string | Date }

const toSetting = (row: any): StationSetting => ({
  id: row.id, station_id: row.station_id, station_name: row.station_name, county: row.county ?? null, town: row.town ?? null, since: row.since,
});

/** Oldest first. */
export async function stationHistory(): Promise<StationSetting[]> {
  const rows = await database()`SELECT id, station_id, station_name, county, town, since FROM weather_stations ORDER BY since`;
  return rows.map(toSetting);
}

export async function currentStation(): Promise<StationSetting | null> {
  return (await stationHistory()).at(-1) ?? null;
}

/** The station in force at `time`. Before the first setting the first station counts (e.g. older CODiS imports). */
export function stationAt(history: StationSetting[], time: number): StationSetting | null {
  let found: StationSetting | null = history[0] ?? null;
  for (const setting of history) {
    if (new Date(setting.since).getTime() <= time) found = setting; else break;
  }
  return found;
}

export async function addStation(setting: Omit<StationSetting, 'id' | 'since'>, since = new Date()): Promise<StationSetting[]> {
  await database()`
    INSERT INTO weather_stations (station_id, station_name, county, town, since)
    VALUES (${setting.station_id}, ${setting.station_name}, ${setting.county}, ${setting.town}, ${since})`;
  return stationHistory();
}

/** Fills in where the station is when it was not known (a station carried over from the stored observations). */
export async function updateStationPlace(id: string, county: string, town: string) {
  await database()`UPDATE weather_stations SET county = ${county}, town = ${town} WHERE id = ${id}::uuid`;
}

// ===== Observations =====
// Measured values, in the order of the table and of the CSV columns.
export const WEATHER_FIELDS = [
  'temp', 'hum', 'wind_speed', 'rain_1h_mm', 'rain_day_mm', 'sunshine_h', 'sunshine_1h_h', 'radiation_1h_mj',
] as const;
export type WeatherField = typeof WEATHER_FIELDS[number];

export type WeatherRow = {
  dataset: string;
  station_id: string;
  station_name: string;
  observed_at: Date | string;
  weather?: string | null;
} & Partial<Record<WeatherField, number | null>>;

/** Inserts what is new; an observation already stored (same dataset, station, time) is skipped. Returns how many were new. */
export async function insertWeatherRows(rows: WeatherRow[]): Promise<number> {
  const sql = database();
  let inserted = 0;
  for (const row of rows) {
    const at = new Date(row.observed_at);
    if (!Number.isFinite(at.getTime())) continue;
    const value = (field: WeatherField) => row[field] ?? null;
    const result = await sql`
      INSERT INTO weather_obs (dataset, station_id, station_name, observed_at, temp, hum, wind_speed,
        rain_1h_mm, rain_day_mm, sunshine_h, sunshine_1h_h, radiation_1h_mj, weather)
      VALUES (${row.dataset}, ${row.station_id}, ${row.station_name}, ${at}, ${value('temp')}, ${value('hum')}, ${value('wind_speed')},
        ${value('rain_1h_mm')}, ${value('rain_day_mm')}, ${value('sunshine_h')}, ${value('sunshine_1h_h')},
        ${value('radiation_1h_mj')}, ${row.weather ?? null})
      ON CONFLICT (dataset, station_id, observed_at) DO NOTHING
      RETURNING id`;
    inserted += result.length;
  }
  return inserted;
}

export type StoredWeather = { dataset: string; station_id: string; station_name: string; observed_at: Date | string; weather: string | null }
  & Record<WeatherField, number | null>;

export async function storedWeather(stationIds: string[], start: Date, end: Date, limit = 20000): Promise<StoredWeather[]> {
  if (!stationIds.length) return [];
  const sql = database();
  return sql`
    SELECT dataset, station_id, station_name, observed_at, temp, hum, wind_speed,
      rain_1h_mm, rain_day_mm, sunshine_h, sunshine_1h_h, radiation_1h_mj, weather
    FROM weather_obs
    WHERE station_id IN ${sql(stationIds)} AND observed_at >= ${start} AND observed_at <= ${end}
    ORDER BY observed_at, dataset LIMIT ${limit}`;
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
