// /api/v1/weather: the fixed CWA station, current observation + township forecast, stored observations.
import { apiRequest } from './client';

export const weatherApi = {
  current: () => apiRequest<{ data: any }>('/weather/current', { timeoutMs: 15000 }),
  stations: () => apiRequest<{ data: any[] }>('/weather/stations', { timeoutMs: 15000 }),
  station: () => apiRequest<{ current: any; history: any[] }>('/weather/station'),
  changeStation: (stationId: string) => apiRequest('/weather/station', { method: 'POST', body: { station_id: stationId }, timeoutMs: 15000 }),
  stored: (start: Date, end: Date) =>
    apiRequest<{ records: any[]; stations?: any[] }>('/weather/stored', { timeoutMs: 15000, query: { start: start.toISOString(), end: end.toISOString() } }),
};
