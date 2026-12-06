// ==============================================================================
// weather_obs：存下來的氣象署觀測，給訓練（CSV）和圖表用。
// 時間 observed_at 是氣象署給的觀測時間；fetched_at 是後端抓到的時間。
// dataset：O-A0001-001／O-A0002-001／O-A0003-001（poller 抓的），CODiS（scripts/import-codis.ts 匯入的歷史逐時資料）
// 只存晾衣用得到的欄位；風向、氣壓、陣風、紫外線、10 分鐘雨量和原始 JSON 都不存。
//
// weather_stations：全站固定的一個觀測站，換站時新增一筆（since = 換站時間），舊資料仍配當時的測站。
// 建表在 db/schema/weather.schema.ts；配對、換算這些純函式在 services/weather/observations.ts。
// ==============================================================================
import { requireSql } from '../client';

// ===== The fixed station and its history =====
export interface StationSetting { id?: string; station_id: string; station_name: string; county: string | null; town: string | null; since: string | Date }

const toSetting = (row: any): StationSetting => ({
  id: row.id, station_id: row.station_id, station_name: row.station_name, county: row.county ?? null, town: row.town ?? null, since: row.since,
});

/** Oldest first. */
export async function stationHistory(): Promise<StationSetting[]> {
  const rows = await requireSql('weather')`SELECT id, station_id, station_name, county, town, since FROM weather_stations ORDER BY since`;
  return rows.map(toSetting);
}

export async function currentStation(): Promise<StationSetting | null> {
  return (await stationHistory()).at(-1) ?? null;
}

export async function addStation(setting: Omit<StationSetting, 'id' | 'since'>, since = new Date()): Promise<StationSetting[]> {
  await requireSql('weather')`
    INSERT INTO weather_stations (station_id, station_name, county, town, since)
    VALUES (${setting.station_id}, ${setting.station_name}, ${setting.county}, ${setting.town}, ${since})`;
  return stationHistory();
}

/** Fills in where the station is when it was not known (a station carried over from the stored observations). */
export async function updateStationPlace(id: string, county: string, town: string) {
  await requireSql('weather')`UPDATE weather_stations SET county = ${county}, town = ${town} WHERE id = ${id}::uuid`;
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
  const sql = requireSql('weather');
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
  const sql = requireSql('weather');
  return sql`
    SELECT dataset, station_id, station_name, observed_at, temp, hum, wind_speed,
      rain_1h_mm, rain_day_mm, sunshine_h, sunshine_1h_h, radiation_1h_mj, weather
    FROM weather_obs
    WHERE station_id IN ${sql(stationIds)} AND observed_at >= ${start} AND observed_at <= ${end}
    ORDER BY observed_at, dataset LIMIT ${limit}`;
}
