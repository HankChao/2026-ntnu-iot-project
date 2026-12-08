// Live drying predictions, written by the Python predictor service (predictor/).
//
// The app only creates the tables (db/schema/prediction.schema.ts) and reads them.
// The site never depends on the predictor: a session whose newest shown prediction is missing,
// older than LIVE_MAX_AGE_MS, or switched off in the settings falls back to the starting estimate
// (predicted_min, the garment's average from prediction.ts), with source 'baseline'. A session without
// a garment (started by the clip itself, 未指定衣物) has no starting estimate: eta_at is null.
import type { Sql } from '../../db/client';
import * as prediction from '../../db/repositories/prediction.repo';
import type { PredictionRow } from '../../db/repositories/prediction.repo';
import { getSettings } from '../settings.service';

export type { PredictionRow };

const MIN = 60000;
export const LIVE_MAX_AGE_MS = 5 * MIN;
// The predictor runs every minute; three missed runs means it is not running.
export const PREDICTOR_STALE_MS = 3 * MIN;

// Method names come from the predictor's registry ('ekf', 'rf', or one added later).
export type LiveSource = string;
export interface Live {
  source: LiveSource;            // 'baseline' = the starting estimate, no live prediction
  scenario: string | null;       // H: the garment has records, N1: measured dry weight, N0: neither
  eta_at: Date | null;           // when the garment is expected to be dry; null: no estimate
  progress: number | null;       // 0–1; null without a live prediction
  updated_at: Date | null;       // when the predictor wrote it
}

// Pure: the live state of one active session.
export function liveOf(dryAt: Date | null, row: PredictionRow | null, enabled: boolean, now: number): Live {
  if (enabled && row && now - new Date(row.created_at).getTime() <= LIVE_MAX_AGE_MS) {
    return {
      source: row.method, scenario: row.scenario, eta_at: new Date(row.eta_at),
      progress: row.progress == null ? null : Number(row.progress), updated_at: new Date(row.created_at),
    };
  }
  return { source: 'baseline', scenario: null, eta_at: dryAt, progress: null, updated_at: null };
}

async function predictionEnabled(): Promise<boolean> {
  return (await getSettings()).prediction_enabled;
}

// Adds `live` to every active session. Demo sessions always get the baseline (the predictor only
// handles real clips); ended sessions keep live: null. `sql` is the caller's transaction, if any.
export async function attachLive<T extends { id: string; ended_at: Date | null; is_demo: boolean; dry_at: Date | null; live?: Live | null }>(
  sessions: T[], sql?: Sql,
): Promise<T[]> {
  const active = sessions.filter((s) => !s.ended_at);
  if (!active.length) return sessions;
  const real = active.filter((s) => !s.is_demo).map((s) => s.id);
  const rows = await prediction.latestShownPredictions(real, sql);
  const enabled = await predictionEnabled();
  const now = Date.now();
  for (const s of active) {
    const row = s.is_demo ? null : rows.find((r) => r.session_id === s.id) ?? null;
    s.live = liveOf(s.dry_at, row, enabled, now);
  }
  return sessions;
}

// The prediction history of one session (oldest first) and the newest shown curve.
export async function predictionHistory(sessionId: string) {
  const { history, curve } = await prediction.predictionsOfSession(sessionId);
  return {
    history: history.map((r: any) => ({ ...r, progress: r.progress == null ? null : Number(r.progress) })),
    curve: curve ? { created_at: curve.created_at, method: curve.method, ...curve.curve } : null,
  };
}

// Whether predictions are on, whether the predictor is running, and the active models.
export async function predictorStatus() {
  const { status, models, requests } = await prediction.predictorStatusRows();
  const updated = status ? new Date(status.updated_at) : null;
  return {
    enabled: await predictionEnabled(),
    online: updated !== null && Date.now() - updated.getTime() <= PREDICTOR_STALE_MS,
    updated_at: updated,
    info: status?.info ?? null,
    models: models.map((m: any) => ({ ...m, cv_mae_h: m.cv_mae_h == null ? null : Number(m.cv_mae_h) })),
    requests,  // newest first; done_at null = waiting for the predictor
  };
}

// Asks the predictor to retrain on its next run (about a minute). A request still waiting is reused.
export const requestRetrain = () => prediction.insertRetrainRequest();
