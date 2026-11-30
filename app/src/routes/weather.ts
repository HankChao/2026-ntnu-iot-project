import { Hono } from 'hono';
import { loadObservations, loadRainfall, type Observation, type RainObservation } from '../weather/cwa';
import { loadTownshipForecast, TOWNSHIP_DATASETS } from '../weather/forecast';
import { addStation, currentStation, stationHistory, storedForHistory, weatherState, type StationSetting } from '../weather/store';
import { pollSoon, weatherPoller } from '../weather/poller';

// ==============================================================================
// 戶外天氣：全站一個固定測站（weather_stations），網頁上改，改了之後從那時起存新測站的資料。
//   GET  /stations   選測站用的清單（氣象署現有的測站）
//   GET  /station    目前測站與換站紀錄
//   POST /station    換站 { station_id }
//   GET  /current    固定測站的目前觀測＋所在行政區的鄉鎮預報
//   GET  /stored     存下來的觀測（每筆用當時的測站）
// ==============================================================================

export const weatherRoute = new Hono();

const round1 = (value: number | null | undefined) => (value == null ? null : Math.round(value * 10) / 10);
const dbUnavailable = '資料庫無法讀取，氣象測站設定暫時不可用';

export interface StationOption { id: string; name: string; county: string; town: string; has_weather: boolean; has_sunshine: boolean; has_rain: boolean }

/** Stations with a temperature, grouped by county / town for the picker. Pure. */
export function stationOptions(observations: Observation[], gauges: RainObservation[]): StationOption[] {
  const rainIds = new Set(gauges.map((gauge) => gauge.id));
  return observations
    .filter((item) => item.temp !== null && item.town)
    .map((item) => ({
      id: item.id, name: item.name, county: item.county, town: item.town,
      has_weather: item.weather !== null, has_sunshine: item.sunshine_h !== null, has_rain: rainIds.has(item.id),
    }))
    .sort((a, b) => a.county.localeCompare(b.county, 'zh-Hant') || a.town.localeCompare(b.town, 'zh-Hant') || a.name.localeCompare(b.name, 'zh-Hant'));
}

/** The station's current values, with the rain of the gauge of the same id. Pure. */
export function currentValues(observation: Observation | undefined, gauge: RainObservation | undefined) {
  if (!observation && !gauge) return null;
  return {
    observed_at: observation?.observed_at ?? gauge?.observed_at ?? null,
    weather: observation?.weather ?? null,
    temp: round1(observation?.temp),
    hum: round1(observation?.hum),
    wind_speed: round1(observation?.wind_speed),
    rain_1h_mm: round1(gauge?.rain_1h_mm),
    rain_day_mm: round1(gauge?.rain_day_mm ?? observation?.rain_mm),
    sunshine_h: round1(observation?.sunshine_h),
  };
}

const gaugesOrNone = () => loadRainfall().catch(() => [] as RainObservation[]);

weatherRoute.get('/stations', async (context) => {
  try {
    const [observations, gauges] = await Promise.all([loadObservations(), gaugesOrNone()]);
    const options = stationOptions([...observations.values()], gauges).filter((item) => TOWNSHIP_DATASETS[item.county]);
    return context.json({ success: true, data: options });
  } catch (error) {
    return context.json({ success: false, error: (error as Error).message }, 502);
  }
});

weatherRoute.get('/station', async (context) => {
  if (!weatherState.schemaReady) return context.json({ success: false, error: dbUnavailable }, 503);
  try {
    const history = await stationHistory();
    return context.json({ success: true, current: history.at(-1) ?? null, history });
  } catch {
    return context.json({ success: false, error: dbUnavailable }, 503);
  }
});

weatherRoute.post('/station', async (context) => {
  let body: any;
  try { body = await context.req.json(); } catch { return context.json({ success: false, error: '內容必須是 JSON' }, 400); }
  const stationId = typeof body?.station_id === 'string' ? body.station_id.trim() : '';
  if (!/^[0-9A-Z]{4,8}$/.test(stationId)) return context.json({ success: false, error: '測站代號格式錯誤' }, 400);
  if (!weatherState.schemaReady) return context.json({ success: false, error: dbUnavailable }, 503);
  let history: StationSetting[];
  try { history = await stationHistory(); } catch { return context.json({ success: false, error: dbUnavailable }, 503); }
  if (history.at(-1)?.station_id === stationId) return context.json({ success: false, error: '已經是這個測站' }, 409);
  let observation: Observation | undefined;
  try {
    observation = (await loadObservations()).get(stationId);
  } catch (error) {
    return context.json({ success: false, error: `無法向氣象署確認測站：${(error as Error).message}` }, 502);
  }
  if (!observation) return context.json({ success: false, error: '氣象署目前沒有這個測站的資料' }, 400);
  try {
    history = await addStation({ station_id: observation.id, station_name: observation.name, county: observation.county, town: observation.town });
  } catch {
    return context.json({ success: false, error: '資料庫無法寫入，測站沒有更改' }, 503);
  }
  pollSoon();
  return context.json({ success: true, current: history.at(-1) ?? null, history }, 201);
});

weatherRoute.get('/current', async (context) => {
  if (!weatherState.schemaReady) return context.json({ success: false, error: dbUnavailable }, 503);
  let station: StationSetting | null;
  try { station = await currentStation(); } catch { return context.json({ success: false, error: dbUnavailable }, 503); }
  if (!station) return context.json({ success: true, data: { station: null, current: null, forecast: [], forecast_error: null, forecast_updated_at: null } });
  try {
    const [observations, gauges] = await Promise.all([loadObservations(), gaugesOrNone()]);
    const observation = observations.get(station.station_id);
    const gauge = gauges.find((item) => item.id === station.station_id);
    const county = station.county ?? observation?.county ?? '';
    const town = station.town ?? observation?.town ?? '';
    let forecast: Awaited<ReturnType<typeof loadTownshipForecast>> | null = null;
    let forecastError: string | null = null;
    try { forecast = await loadTownshipForecast(county, town); } catch (error) { forecastError = (error as Error).message; }
    return context.json({
      success: true,
      data: {
        station: { ...station, county: county || null, town: town || null },
        current: currentValues(observation, gauge),
        forecast: forecast?.slots ?? [],
        forecast_updated_at: forecast?.updatedAt ?? null,
        forecast_error: forecastError,
      },
    });
  } catch (error) {
    return context.json({ success: false, error: (error as Error).message }, 502);
  }
});

// ===== Stored observations (weather_obs) =====
export const STORED_MAX_DAYS = 7;

// What the poller has stored, in time order (each row from the station in force at its time), and whether it is running.
weatherRoute.get('/stored', async (context) => {
  const now = new Date();
  const startText = context.req.query('start');
  const endText = context.req.query('end');
  const start = startText === undefined ? new Date(now.getTime() - 24 * 60 * 60000) : new Date(startText);
  const end = endText === undefined ? now : new Date(endText);
  if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || start > end ||
      end.getTime() - start.getTime() > STORED_MAX_DAYS * 24 * 60 * 60000) {
    return context.json({ success: false, error: `時間範圍最多 ${STORED_MAX_DAYS} 天，結束需晚於開始` }, 400);
  }
  const poller = { ...weatherPoller };
  if (!weatherState.schemaReady) return context.json({ success: false, error: '資料庫無法讀取，戶外觀測紀錄暫時不可用', poller }, 503);
  try {
    const history = await stationHistory();
    const records = await storedForHistory(history, start, end);
    return context.json({ success: true, start: start.toISOString(), end: end.toISOString(), stations: history, records, poller });
  } catch {
    return context.json({ success: false, error: '資料庫無法讀取，戶外觀測紀錄暫時不可用', poller }, 503);
  }
});
