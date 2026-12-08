import { describe, expect, it } from 'bun:test';
import { mount } from './helpers';
import { clothesApi } from '../src/routes';
import { liveOf } from '../src/services/clothes/livePrediction';

const NOTICE = '44444444-4444-4444-8444-444444444444';

describe('Notice API without a database', () => {
  const app = mount('/clothes', clothesApi);
  it('answers 503 instead of pretending to succeed', async () => {
    expect((await app.request('/clothes/notices')).status).toBe(503);
    expect((await app.request('/clothes/notices?unread=1')).status).toBe(503);
    expect((await app.request('/clothes/notices/read-all', { method: 'POST' })).status).toBe(503);
    expect((await app.request(`/clothes/notices/${NOTICE}/read`, { method: 'POST' })).status).toBe(503);
  });
  it('answers 404 for an id that cannot be a notice', async () => {
    expect((await app.request('/clothes/notices/n1/read', { method: 'POST' })).status).toBe(404);
  });
});

describe('Sessions without a garment', () => {
  it('have no starting estimate until a garment is picked', () => {
    expect(liveOf(null, null, true, Date.now())).toEqual({ source: 'baseline', scenario: null, eta_at: null, progress: null, updated_at: null });
  });
});
