import { describe, expect, it } from 'bun:test';
import { mount } from './helpers';
import { clothesApi } from '../src/routes';
import { HttpError } from '../src/lib/errors';
import { parseClipPatch } from '../src/services/clothes/drying.validation';
import { parseDryWeight } from '../src/services/clothes/dryWeight';
import { LIVE_MAX_AGE_MS, liveOf } from '../src/services/clothes/livePrediction';
import { parseSettingsPatch } from '../src/services/settings.service';

const CLIP = '11111111-1111-4111-8111-111111111111';
const GARMENT = '22222222-2222-4222-8222-222222222222';
const SESSION = '33333333-3333-4333-8333-333333333333';
const status = (fn: () => unknown) => { try { fn(); return 0; } catch (error) { return error instanceof HttpError ? error.status : -1; } };

describe('Live prediction', () => {
  const dryAt = new Date('2026-12-06T10:00:00Z');
  const now = new Date('2026-12-06T08:00:00Z').getTime();
  const row = (ageMs: number) => ({
    session_id: SESSION, created_at: new Date(now - ageMs), method: 'ekf', scenario: 'H',
    eta_at: new Date('2026-12-06T09:30:00Z'), progress: 0.62,
  });

  it('uses a fresh prediction from the predictor', () => {
    expect(liveOf(dryAt, row(60_000), true, now)).toEqual({
      source: 'ekf', scenario: 'H', eta_at: new Date('2026-12-06T09:30:00Z'), progress: 0.62, updated_at: new Date(now - 60_000),
    });
  });

  it('falls back to the starting estimate when the prediction is missing, stale or switched off', () => {
    const baseline = { source: 'baseline', scenario: null, eta_at: dryAt, progress: null, updated_at: null };
    expect(liveOf(dryAt, null, true, now)).toEqual(baseline);
    expect(liveOf(dryAt, row(LIVE_MAX_AGE_MS + 1), true, now)).toEqual(baseline);
    expect(liveOf(dryAt, row(60_000), false, now)).toEqual(baseline);
    expect(liveOf(dryAt, row(LIVE_MAX_AGE_MS), true, now).source).toBe('ekf');
  });

  it('keeps a missing progress (random forest) as null', () => {
    expect(liveOf(dryAt, { ...row(0), method: 'rf', progress: null }, true, now).progress).toBeNull();
  });
});

describe('Dry weight and clip weight', () => {
  it('accepts a clip reading or grams typed in', () => {
    expect(parseDryWeight({ source: 'clip', clip_id: CLIP })).toEqual({ source: 'clip', clip_id: CLIP });
    expect(parseDryWeight({ source: 'manual', clip_id: CLIP, grams: 152.5 })).toEqual({ source: 'manual', clip_id: CLIP, grams: 152.5 });
    for (const body of [
      null, [], {}, { source: 'clip' }, { source: 'clip', clip_id: 'c1' }, { source: 'clip', clip_id: CLIP, grams: 1 },
      { source: 'manual', clip_id: CLIP }, { source: 'manual', clip_id: CLIP, grams: 0 }, { source: 'manual', clip_id: CLIP, grams: 6000 },
      { source: 'scale', clip_id: CLIP }, { source: 'clip', clip_id: CLIP, extra: 1 },
    ]) expect(status(() => parseDryWeight(body))).toBe(400);
  });

  it('lets a clip weight be set or cleared', () => {
    expect(parseClipPatch({ clip_weight_g: 18.4 })).toEqual({ clip_weight_g: 18.4 });
    expect(parseClipPatch({ clip_weight_g: null })).toEqual({ clip_weight_g: null });
    for (const value of [-1, 1000, '18', Number.NaN]) expect(status(() => parseClipPatch({ clip_weight_g: value }))).toBe(400);
  });

  it('has a prediction switch in the site settings', () => {
    expect(parseSettingsPatch({ prediction_enabled: false })).toEqual({ prediction_enabled: false });
    expect(() => parseSettingsPatch({ prediction_enabled: 'off' })).toThrow();
  });

  it('has the automatic retraining times in the site settings (null turns one off)', () => {
    expect(parseSettingsPatch({ predict_retrain_hour: 0, predict_retrain_delay_min: 1440 })).toEqual({ predict_retrain_hour: 0, predict_retrain_delay_min: 1440 });
    expect(parseSettingsPatch({ predict_retrain_hour: null, predict_retrain_delay_min: null })).toEqual({ predict_retrain_hour: null, predict_retrain_delay_min: null });
    for (const body of [{ predict_retrain_hour: 24 }, { predict_retrain_hour: 3.5 }, { predict_retrain_hour: '3' }, { predict_retrain_delay_min: -1 }, { predict_retrain_delay_min: 1441 }]) {
      expect(() => parseSettingsPatch(body)).toThrow();
    }
  });
});

describe('Prediction routes without a database', () => {
  const app = mount('/clothes', clothesApi);
  const send = (method: string, path: string, body?: unknown) => app.request(path, {
    method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body),
  });

  it('answers 503 instead of pretending to succeed', async () => {
    expect((await app.request('/clothes/prediction/status')).status).toBe(503);
    expect((await send('POST', '/clothes/prediction/retrain')).status).toBe(503);
    expect((await app.request(`/clothes/sessions/${SESSION}/prediction`)).status).toBe(503);
    expect((await send('POST', `/clothes/garments/${GARMENT}/dry-weight`, { source: 'clip', clip_id: CLIP })).status).toBe(503);
    expect((await send('DELETE', `/clothes/garments/${GARMENT}/dry-weight`)).status).toBe(503);
  });

  it('answers 400 for a bad dry-weight body and 404 for a bad id before touching the database', async () => {
    expect((await send('POST', `/clothes/garments/${GARMENT}/dry-weight`, { source: 'manual', clip_id: CLIP })).status).toBe(400);
    expect((await app.request(`/clothes/sessions/not-a-uuid/prediction`)).status).toBe(404);
  });
});
