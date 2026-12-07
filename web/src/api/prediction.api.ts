// /api/v1/clothes/prediction and /sessions/:id/prediction: the predictor service as the site sees it
// (composables/usePrediction.ts maps the rows).
import { apiRequest } from './client';

export const predictionApi = {
  status: () => apiRequest<{ status: any }>('/clothes/prediction/status'),
  // Queues a retrain for the predictor's next run; a request still waiting is reused.
  retrain: () => apiRequest<{ request: any; created: boolean }>('/clothes/prediction/retrain', { method: 'POST' }),
  session: (sessionId: string) =>
    apiRequest<{ live: any; started_at: string; history: any[]; curve: any }>(`/clothes/sessions/${encodeURIComponent(sessionId)}/prediction`),
};
