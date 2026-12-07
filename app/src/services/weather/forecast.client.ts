import { fetchDataset, num } from './cwa.client';

// ==============================================================================
// 鄉鎮預報（F-D0047 系列「臺灣各縣市鄉鎮未來 3 天天氣預報」），用固定測站所在的縣市＋行政區。
// 每 3 小時一筆：天氣現象（含 WeatherCode 01–42）、3 小時降雨機率；溫度、舒適度是每小時一筆，
// 取每段開始那一小時的值。資料集編號 2026-11-30 用 API 核對過（LocationsName）。
// 抓不到就回錯誤，不拿縣市預報或舊資料冒充。
// ==============================================================================

export const TOWNSHIP_DATASETS: Record<string, string> = {
  宜蘭縣: 'F-D0047-001', 桃園市: 'F-D0047-005', 新竹縣: 'F-D0047-009', 苗栗縣: 'F-D0047-013',
  彰化縣: 'F-D0047-017', 南投縣: 'F-D0047-021', 雲林縣: 'F-D0047-025', 嘉義縣: 'F-D0047-029',
  屏東縣: 'F-D0047-033', 臺東縣: 'F-D0047-037', 花蓮縣: 'F-D0047-041', 澎湖縣: 'F-D0047-045',
  基隆市: 'F-D0047-049', 新竹市: 'F-D0047-053', 嘉義市: 'F-D0047-057', 臺北市: 'F-D0047-061',
  高雄市: 'F-D0047-065', 新北市: 'F-D0047-069', 臺中市: 'F-D0047-073', 臺南市: 'F-D0047-077',
  連江縣: 'F-D0047-081', 金門縣: 'F-D0047-085',
};
const FORECAST_TTL_MS = 30 * 60 * 1000;

export interface ForecastSlot {
  start: string;
  end: string;
  weather: string | null;
  weather_code: number | null;
  rain_probability: number | null;
  temp: number | null;
  comfort: string | null;
}

const value = (slot: any, key: string) => slot?.ElementValue?.[0]?.[key];
const elementTimes = (location: any, name: string): any[] =>
  (location?.WeatherElement ?? []).find((element: any) => element?.ElementName === name)?.Time ?? [];

/** One town's Location object → 3-hour slots in time order. */
export function parseTownshipLocation(location: any): ForecastSlot[] {
  const pop = new Map<string, number | null>();
  for (const slot of elementTimes(location, '3小時降雨機率')) pop.set(slot.StartTime, num(value(slot, 'ProbabilityOfPrecipitation')));
  const hourly = (name: string, key: string) => {
    const map = new Map<number, unknown>();
    for (const slot of elementTimes(location, name)) map.set(Date.parse(slot.DataTime), value(slot, key));
    return map;
  };
  const temps = hourly('溫度', 'Temperature');
  const comforts = hourly('舒適度指數', 'ComfortIndexDescription');
  return elementTimes(location, '天氣現象')
    .filter((slot) => slot?.StartTime)
    .map((slot) => {
      const at = Date.parse(slot.StartTime);
      const weather = String(value(slot, 'Weather') ?? '').trim();
      const comfort = String(comforts.get(at) ?? '').trim();
      return {
        start: slot.StartTime,
        end: slot.EndTime ?? '',
        weather: weather || null,
        weather_code: num(value(slot, 'WeatherCode')),
        rain_probability: pop.get(slot.StartTime) ?? null,
        temp: num(temps.get(at)),
        comfort: comfort || null,
      };
    })
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
}

export function findTown(json: any, town: string): any | undefined {
  for (const group of json?.records?.Locations ?? []) {
    const found = (group?.Location ?? []).find((location: any) => location?.LocationName === town);
    if (found) return found;
  }
  return undefined;
}

const cache = new Map<string, { at: number; slots: ForecastSlot[] }>();

/** 3-hour slots for a town; slots already over are dropped. */
export async function loadTownshipForecast(county: string, town: string): Promise<{ slots: ForecastSlot[]; updatedAt: number }> {
  const dataset = TOWNSHIP_DATASETS[county];
  if (!dataset) throw new Error(`沒有「${county}」的鄉鎮預報`);
  if (!town) throw new Error('測站沒有行政區，無法取得鄉鎮預報');
  const key = `${county}|${town}`;
  let entry = cache.get(key);
  if (!entry || Date.now() - entry.at >= FORECAST_TTL_MS) {
    const location = findTown(await fetchDataset(dataset, undefined, { LocationName: town }), town);
    if (!location) throw new Error(`鄉鎮預報裡找不到${county}${town}`);
    const slots = parseTownshipLocation(location);
    if (!slots.length) throw new Error('鄉鎮預報沒有資料');
    entry = { at: Date.now(), slots };
    cache.set(key, entry);
  }
  const now = Date.now();
  return { slots: entry.slots.filter((slot) => !slot.end || Date.parse(slot.end) > now), updatedAt: entry.at };
}
