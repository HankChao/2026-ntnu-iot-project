// /api/v1/clothes/firmware: images, rollouts, jobs. Changes are announced over /ws (firmware_update).
import { apiRequest } from './client';

export interface ServerJob {
  id: string; clip_id: string; clip_name: string; image_id: string; version: string;
  state: 'queued' | 'downloading' | 'done' | 'failed' | 'cancelled'; progress: number; detail: string | null; created_at: string; updated_at: string;
}
export interface FirmwareState {
  max_bytes: number;
  images: Array<{ id: string; filename: string; version: string; project: string; built: string; elf_sha: string; size: number; uploaded_at: string }>;
  jobs: ServerJob[];
  clips: Array<{ clip_id: string; version: string; elf_sha: string; reported_at: string }>;
}

export const firmwareApi = {
  state: () => apiRequest<FirmwareState>('/clothes/firmware'),
  upload: (file: File) => {
    const form = new FormData();
    form.set('file', file);
    return apiRequest<{ image: FirmwareState['images'][number] }>('/clothes/firmware', { method: 'POST', body: form, timeoutMs: 60000 });
  },
  rollout: (imageId: string, clipIds: string[] | 'all') =>
    apiRequest<{ started: number; current: number }>(`/clothes/firmware/${encodeURIComponent(imageId)}/rollout`, { method: 'POST', body: { clip_ids: clipIds } }),
  cancel: (jobId: string) => apiRequest(`/clothes/firmware/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }),
};
