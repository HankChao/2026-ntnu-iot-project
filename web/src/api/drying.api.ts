// /api/v1/clothes/{clips,garments,sessions,demo}: clip settings, the garment library, drying sessions.
// Rows are returned as the server sends them (snake_case); composables/useDrying.ts maps them.
import { apiRequest } from './client';

const id = (value: string) => encodeURIComponent(value);
const demo = (include: boolean) => (include ? { demo: 'include' } : undefined);

export interface GarmentBody { name: string; style: string; color: string; material: string }
// A garment's dry weight: 'clip' reads the clip's weight now, 'manual' is grams of the garment alone.
export type DryWeightBody = { source: 'clip'; clip_id: string } | { source: 'manual'; clip_id: string; grams: number };

export const dryingApi = {
  // ===== Clips =====
  clips: (includeDemo: boolean) => apiRequest<{ clips: any[] }>('/clothes/clips', { query: demo(includeDemo) }),
  patchClip: (clipId: string, patch: { name?: string; airbox_id?: string | null; predict_method?: string; clip_weight_g?: number | null }) =>
    apiRequest<{ clip: any }>(`/clothes/clips/${id(clipId)}`, { method: 'PATCH', body: patch }),
  deleteClip: (clipId: string) => apiRequest(`/clothes/clips/${id(clipId)}`, { method: 'DELETE' }),
  addDivider: (clipId: string, divider: { since: string; divider_ohm: number; open_count: number }) =>
    apiRequest<{ dividers: any[] }>(`/clothes/clips/${id(clipId)}/dividers`, { method: 'POST', body: divider }),
  deleteDivider: (clipId: string, dividerId: string) =>
    apiRequest<{ dividers: any[] }>(`/clothes/clips/${id(clipId)}/dividers/${id(dividerId)}`, { method: 'DELETE' }),
  addScale: (clipId: string, scale: { since: string; tare_count: number; counts_per_gram: number }) =>
    apiRequest<{ scales: any[] }>(`/clothes/clips/${id(clipId)}/scales`, { method: 'POST', body: scale }),
  deleteScale: (clipId: string, scaleId: string) =>
    apiRequest<{ scales: any[] }>(`/clothes/clips/${id(clipId)}/scales/${id(scaleId)}`, { method: 'DELETE' }),

  // ===== Garments =====
  garments: (includeDemo: boolean) => apiRequest<{ garments: any[] }>('/clothes/garments', { query: demo(includeDemo) }),
  addGarment: (garment: GarmentBody & { is_demo: boolean }) =>
    apiRequest<{ garment: any }>('/clothes/garments', { method: 'POST', body: garment }),
  patchGarment: (garmentId: string, patch: Partial<GarmentBody>) =>
    apiRequest<{ garment: any }>(`/clothes/garments/${id(garmentId)}`, { method: 'PATCH', body: patch }),
  deleteGarment: (garmentId: string) => apiRequest(`/clothes/garments/${id(garmentId)}`, { method: 'DELETE' }),
  setDryWeight: (garmentId: string, body: DryWeightBody) =>
    apiRequest<{ garment: any }>(`/clothes/garments/${id(garmentId)}/dry-weight`, { method: 'POST', body }),
  clearDryWeight: (garmentId: string) => apiRequest(`/clothes/garments/${id(garmentId)}/dry-weight`, { method: 'DELETE' }),

  // ===== Sessions =====
  activeSessions: (includeDemo: boolean) => apiRequest<{ sessions: any[] }>('/clothes/sessions/active', { query: demo(includeDemo) }),
  // Ended sessions, newest first; limit 1–1000.
  records: (includeDemo: boolean, limit: number) =>
    apiRequest<{ records: any[]; total: number }>('/clothes/sessions', { query: { ...demo(includeDemo), limit } }),
  session: (sessionId: string) => apiRequest<{ session: any }>(`/clothes/sessions/${id(sessionId)}`),
  startSession: (body: { clip_id: string; garment_id?: string; garment?: GarmentBody; demo?: { seed: number; elapsed_min: number } }) =>
    apiRequest<{ session: any }>('/clothes/sessions', { method: 'POST', body }),
  swapGarment: (sessionId: string, garmentId: string) =>
    apiRequest<{ session: any }>(`/clothes/sessions/${id(sessionId)}/garment`, { method: 'PATCH', body: { garment_id: garmentId } }),
  endSession: (sessionId: string, outcome: 'dry' | 'early' | 'cancel') =>
    apiRequest<{ session: any }>(`/clothes/sessions/${id(sessionId)}/end`, { method: 'POST', body: { outcome } }),
  patchRecord: (sessionId: string, patch: { garment_id?: string; started_at?: string; ended_at?: string }) =>
    apiRequest<{ session: any }>(`/clothes/sessions/${id(sessionId)}`, { method: 'PATCH', body: patch }),
  deleteRecord: (sessionId: string) => apiRequest(`/clothes/sessions/${id(sessionId)}`, { method: 'DELETE' }),

  // ===== Demo data =====
  resetDemo: () => apiRequest('/clothes/demo/reset', { method: 'POST' }),
};
