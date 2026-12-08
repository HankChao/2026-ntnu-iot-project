// /api/v1/clothes/notices: what the automatic dryness detection tells the user (docs/DRY-DETECTION.md).
import { apiRequest } from './client';

export const noticesApi = {
  // Newest first, at most 50.
  list: (unreadOnly: boolean) => apiRequest<{ notices: any[] }>('/clothes/notices', { query: unreadOnly ? { unread: '1' } : undefined }),
  read: (noticeId: string) => apiRequest(`/clothes/notices/${encodeURIComponent(noticeId)}/read`, { method: 'POST' }),
  readAll: () => apiRequest<{ count: number }>('/clothes/notices/read-all', { method: 'POST' }),
};
