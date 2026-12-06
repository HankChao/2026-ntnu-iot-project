// Outdoor weather of the site's one fixed CWA station (set on the weather page, stored on the server):
// its current values and the 3-hour township forecast of its district. Module-level shared state,
// refreshed every 10 minutes while a page using it is mounted.
import { onMounted, onUnmounted, ref } from 'vue';
import { weatherApi } from '../api/weather.api';

export interface WeatherStation { id?: string; station_id: string; station_name: string; county: string | null; town: string | null; since: string }

export interface OutdoorNow {
  observed_at: string | null;
  /** O-A0003 weather text (e.g. 晴, 晴有靄); null for stations without it */
  weather: string | null;
  temp: number | null;
  hum: number | null;
  /** 10-minute average */
  wind_speed: number | null;
  /** rain gauge of the same station id; null without one */
  rain_1h_mm: number | null;
  /** since 00:00 today, not whether it rains now */
  rain_day_mm: number | null;
  /** hours of sunshine so far today */
  sunshine_h: number | null;
}

export interface ForecastSlot {
  start: string;
  end: string;
  weather: string | null;
  weather_code: number | null;
  rain_probability: number | null;
  temp: number | null;
  comfort: string | null;
}

export interface StationOption { id: string; name: string; county: string; town: string; has_weather: boolean; has_sunshine: boolean; has_rain: boolean }

const station = ref<WeatherStation | null>(null);
const current = ref<OutdoorNow | null>(null);
const forecast = ref<ForecastSlot[]>([]);
const forecastError = ref<string | null>(null);
const forecastUpdatedAt = ref<number | null>(null);
const loaded = ref(false);
const loading = ref(false);
const error = ref('');
let consumers = 0;
let timer: ReturnType<typeof setInterval> | undefined;
let latestRequest = 0;

async function load() {
  const requestId = ++latestRequest;
  loading.value = true;
  try {
    const data = await weatherApi.current();
    if (requestId !== latestRequest) return;
    station.value = data.data.station;
    current.value = data.data.current;
    forecast.value = data.data.forecast ?? [];
    forecastError.value = data.data.forecast_error ?? null;
    forecastUpdatedAt.value = data.data.forecast_updated_at ?? null;
    error.value = '';
  } catch (err) {
    if (requestId !== latestRequest) return;
    current.value = null;
    forecast.value = [];
    error.value = (err as Error).message || '氣象資料暫時無法取得';
  } finally {
    if (requestId === latestRequest) { loading.value = false; loaded.value = true; }
  }
}

/** Stations the picker can choose from (CWA's current list). */
export async function fetchStations(): Promise<StationOption[]> {
  return (await weatherApi.stations()).data;
}

export async function fetchStationHistory(): Promise<WeatherStation[]> {
  return (await weatherApi.station()).history;
}

/** Changes the fixed station from now on; reloads the current weather on success. Throws the server's message. */
export async function changeStation(stationId: string): Promise<void> {
  await weatherApi.changeStation(stationId);
  await load();
}

// ----- stored observations (charts)
export type StoredField = 'temp' | 'hum' | 'wind_speed' | 'rain_1h_mm' | 'sunshine_h';
export interface StoredRecord {
  dataset: string; station_id: string; station_name: string; observed_at: string; weather: string | null;
  temp: number | null; hum: number | null; wind_speed: number | null; rain_1h_mm: number | null; rain_day_mm: number | null;
  sunshine_h: number | null; sunshine_1h_h: number | null; radiation_1h_mj: number | null;
}
export const STORED_MAX_MS = 7 * 24 * 60 * 60000;

/** What the server stored over [start, end] (at most 7 days), each row from the station in force at its time. */
export async function fetchStoredWeather(start: Date, end: Date): Promise<{ records: StoredRecord[]; stations: WeatherStation[] }> {
  const data = await weatherApi.stored(start, end);
  return { records: data.records, stations: data.stations ?? [] };
}

export function useOutdoorWeather() {
  onMounted(() => {
    consumers += 1;
    void load();
    timer ??= setInterval(() => { void load(); }, 10 * 60 * 1000);
  });
  onUnmounted(() => {
    consumers -= 1;
    if (consumers === 0 && timer) {
      clearInterval(timer);
      timer = undefined;
    }
  });
  return { station, current, forecast, forecastError, forecastUpdatedAt, loaded, loading, error, refresh: load };
}
