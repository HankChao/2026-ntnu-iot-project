// /api/v1/clothes/{latest,history,export,airboxes}: a clip's raw readings next to its air box.
import { apiRequest, apiResponse, type RequestOptions } from './client';

export type Field = 'hx711_raw' | 'ads1115_raw' | 'touch_raw';
export type Reading = { id: string; timestamp: string } & Record<Field, number | null>;
export type AirReading = { timestamp: string; temp: number | null; humi: number | null };
export type AirLatest = Partial<AirReading> & { device_id: string; age_ms: number | null; stale: boolean };
export type Airbox = { device_id: string; display_name: string | null; last_reading: string | null; connected: boolean };

export interface LatestResponse {
  data: Reading | null; server_time: string; age_ms: number | null; air: AirLatest | null;
  stale: boolean; stale_after_ms: number; mqtt_connected: boolean; ingestion_error: string | null;
}
export interface HistoryResponse {
  start: string; end: string; records: Reading[]; truncated: boolean; bucket_seconds: number;
  air: { device_id: string; records: AirReading[] } | null;
}
export interface AirboxesResponse { default_id: string | null; airboxes: Airbox[] }

// clip: the clip's UUID; without it the server uses its first real clip.
export const clothesApi = {
  latest: (clip: string | null, options?: RequestOptions) =>
    apiRequest<LatestResponse>('/clothes/latest', { ...options, query: { clip } }),
  history: (query: { start: Date; end: Date; limit: number; clip?: string | null }, options?: RequestOptions) =>
    apiRequest<HistoryResponse>('/clothes/history', {
      timeoutMs: 15000, ...options,
      query: { start: query.start.toISOString(), end: query.end.toISOString(), limit: query.limit, clip: query.clip },
    }),
  airboxes: (clip: string | null, options?: RequestOptions) =>
    apiRequest<AirboxesResponse>('/clothes/airboxes', { ...options, query: { clip } }),
  // The CSV file (raw readings with grams, ohms, air and outdoor columns).
  exportCsv: (query: { start: Date; end: Date; clip?: string | null }) =>
    apiResponse('/clothes/export', { timeoutMs: 120000, query: { start: query.start.toISOString(), end: query.end.toISOString(), clip: query.clip } }),
};

// Downloads the CSV for [start, end]. Returns the file name and row count; 0 rows = nothing downloaded.
export async function downloadClothesCsv(start: Date, end: Date, clip?: string | null): Promise<{ name: string; rows: number }> {
  const response = await clothesApi.exportCsv({ start, end, clip });
  const blob = await response.blob();
  const text = await blob.text();
  let rows = -1;  // the header line is not a reading
  for (let at = text.indexOf('\n'); at !== -1; at = text.indexOf('\n', at + 1)) rows++;
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'clothes_raw.csv';
  if (rows <= 0) return { name, rows: 0 };
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return { name, rows };
}
