// /api/v1/devices: MAPS air boxes. Live changes come over /ws (sensor, status, online, command_ack).
import { apiRequest, type RequestOptions } from './client';

export type SensorRow = { timestamp: string; [field: string]: number | string | null | undefined };
export interface AirDevice {
  device_id: string; display_name?: string | null; app?: string; version?: string | null; mcu_firmware?: string | null;
  online: boolean; last_seen?: string | null; network?: unknown; modules?: unknown; uptime_sec?: number;
  last_reading?: string | null; latest?: SensorRow | null;  // the newest reading, sent with the list
}
export interface DeviceConfig { device_id: string; sensor_interval: number; status_interval: number; lass_upload: boolean; mqtt_upload: boolean; updated_at?: string }

const id = (value: string) => encodeURIComponent(value);

export const devicesApi = {
  // Every box with its newest reading (no request per box).
  list: (options?: RequestOptions) => apiRequest<{ devices: AirDevice[]; count: number }>('/devices', options),
  get: (deviceId: string, options?: RequestOptions) => apiRequest<{ device: AirDevice; config: DeviceConfig }>(`/devices/${id(deviceId)}`, options),
  rename: (deviceId: string, displayName: string) =>
    apiRequest<{ device: AirDevice }>(`/devices/${id(deviceId)}`, { method: 'PATCH', body: { display_name: displayName } }),
  config: (deviceId: string) => apiRequest<{ config: DeviceConfig }>(`/devices/${id(deviceId)}/config`),
  setConfig: (deviceId: string, config: Partial<DeviceConfig>) =>
    apiRequest<{ config: DeviceConfig }>(`/devices/${id(deviceId)}/config`, { method: 'PATCH', body: config }),
  command: (deviceId: string, action: string, params: Record<string, unknown> = {}) =>
    apiRequest<{ published: boolean; action: string }>(`/devices/${id(deviceId)}/command`, { method: 'POST', body: { action, params } }),
  latestSensor: (deviceId: string, options?: RequestOptions) =>
    apiRequest<{ data: SensorRow }>(`/devices/${id(deviceId)}/sensor/latest`, options),
  // start / end: 'YYYY-MM-DD' (whole days) or ISO times; step: every n-th row.
  history: (deviceId: string, query: { start?: string; end?: string; step?: number }, options?: RequestOptions) =>
    apiRequest<{ records: SensorRow[]; count: number }>(`/devices/${id(deviceId)}/sensor/history`, { timeoutMs: 30000, ...options, query }),
  dates: (deviceId: string, options?: RequestOptions) => apiRequest<{ dates: string[] }>(`/devices/${id(deviceId)}/dates`, options),
};
