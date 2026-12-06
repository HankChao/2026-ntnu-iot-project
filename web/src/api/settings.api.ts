// /api/v1/settings (site-wide settings) and /api/v1/system (health, stats for the settings page).
import { apiRequest } from './client';

export interface Settings {
  demo_data: boolean; prediction_enabled: boolean;
  predict_retrain_hour: number | null; predict_retrain_delay_min: number | null;
}

export const settingsApi = {
  get: () => apiRequest<{ settings: Settings }>('/settings'),
  patch: (patch: Partial<Settings>) => apiRequest<{ settings: Settings }>('/settings', { method: 'PATCH', body: patch }),
  health: () => apiRequest<{ status: string; services: Record<string, string> }>('/system/health'),
  stats: () => apiRequest<{ stats: Record<string, any> }>('/system/stats'),
};
