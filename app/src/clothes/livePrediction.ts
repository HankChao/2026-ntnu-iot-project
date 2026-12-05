// Live drying predictions, written by the Python predictor service (iot_server/predictor).
//
// The app only creates the tables and reads them; the predictor writes session_predictions,
// session_labels, predict_models and predictor_status, and only reads everything else.
// The site never depends on the predictor: a session whose newest shown prediction is missing,
// older than LIVE_MAX_AGE_MS, or switched off in the settings falls back to the starting estimate
// (predicted_min, the garment's average from prediction.ts), with source 'baseline'.
import { dbClient } from '../db/client';
import { getSettings } from '../settings/store';

const MIN = 60000;
export const LIVE_MAX_AGE_MS = 5 * MIN;
// The predictor runs every minute; three missed runs means it is not running.
export const PREDICTOR_STALE_MS = 3 * MIN;

// Method names come from the predictor's registry ('ekf', 'rf', or one added later).
export type LiveSource = string;
export interface Live {
  source: LiveSource;            // 'baseline' = the starting estimate, no live prediction
  scenario: string | null;       // H: the garment has records, N1: measured dry weight, N0: neither
  eta_at: Date;                  // when the garment is expected to be dry
  progress: number | null;       // 0–1; null without a live prediction
  updated_at: Date | null;       // when the predictor wrote it
}

export interface PredictionRow {
  session_id: string; created_at: Date; method: string; scenario: string | null; eta_at: Date; progress: number | null;
}

// Pure: the live state of one active session.
export function liveOf(dryAt: Date, row: PredictionRow | null, enabled: boolean, now: number): Live {
  if (enabled && row && now - new Date(row.created_at).getTime() <= LIVE_MAX_AGE_MS) {
    return {
      source: row.method, scenario: row.scenario, eta_at: new Date(row.eta_at),
      progress: row.progress == null ? null : Number(row.progress), updated_at: new Date(row.created_at),
    };
  }
  return { source: 'baseline', scenario: null, eta_at: dryAt, progress: null, updated_at: null };
}

function database() {
  if (!dbClient.isConnected()) throw new Error('Database unavailable');
  return dbClient.sql;
}

// Needs drying_sessions, garments and clips (ensureDryingSchema) first.
export async function ensurePredictionSchema(): Promise<void> {
  const sql = database();
  // Dry weight of the garment WITH the clip, in grams: the weight it settles at when dry, so it is
  // directly comparable to the dry plateau of a record. 'clip': hung dry on a clip and read;
  // 'manual': typed in (kitchen scale) plus that clip's clip_weight_g.
  await sql`ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_g DOUBLE PRECISION CHECK (dry_weight_g > 0 AND dry_weight_g < 10000)`;
  await sql`ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_source TEXT CHECK (dry_weight_source IN ('clip', 'manual'))`;
  await sql`ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_at TIMESTAMPTZ`;
  // Weight of the clip itself (electrodes and peg) in grams, added to a typed-in dry weight.
  await sql`ALTER TABLE clips ADD COLUMN IF NOT EXISTS clip_weight_g DOUBLE PRECISION CHECK (clip_weight_g >= 0 AND clip_weight_g < 1000)`;
  await sql`
    CREATE TABLE IF NOT EXISTS session_predictions (
      id BIGSERIAL PRIMARY KEY,
      session_id UUID NOT NULL REFERENCES drying_sessions(id) ON DELETE CASCADE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      method TEXT NOT NULL,
      shown BOOLEAN NOT NULL,
      scenario TEXT CHECK (scenario IN ('H', 'N1', 'N0')),
      eta_at TIMESTAMPTZ NOT NULL,
      progress DOUBLE PRECISION CHECK (progress BETWEEN 0 AND 1),
      curve JSONB,
      model_version TEXT
    )`;
  await sql`CREATE INDEX IF NOT EXISTS session_predictions_session_idx ON session_predictions (session_id, created_at DESC)`;
  // Offline truth of a finished 'dry' session (predictor/labels.py). updateRecord deletes the row when
  // the times change so the predictor labels it again.
  await sql`
    CREATE TABLE IF NOT EXISTS session_labels (
      session_id UUID PRIMARY KEY REFERENCES drying_sessions(id) ON DELETE CASCADE,
      valid BOOLEAN NOT NULL,
      reason TEXT NOT NULL,
      w0_g DOUBLE PRECISION,
      w_end_g DOUBLE PRECISION,
      loss_g DOUBLE PRECISION,
      t_dry_h DOUBLE PRECISION,
      rate_gph DOUBLE PRECISION,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  await sql`
    CREATE TABLE IF NOT EXISTS predict_models (
      id BIGSERIAL PRIMARY KEY,
      method TEXT NOT NULL,
      version TEXT NOT NULL UNIQUE,
      trained_at TIMESTAMPTZ NOT NULL,
      n_sessions INTEGER NOT NULL,
      n_garments INTEGER NOT NULL,
      cv_mae_h DOUBLE PRECISION,
      active BOOLEAN NOT NULL DEFAULT false,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  await sql`CREATE UNIQUE INDEX IF NOT EXISTS predict_models_active_idx ON predict_models (method) WHERE active`;
  // One row, refreshed by the predictor every run (chain, version, last errors).
  await sql`
    CREATE TABLE IF NOT EXISTS predictor_status (
      id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      info JSONB NOT NULL DEFAULT '{}'::jsonb
    )`;
  // Requests from the website (retrain now). The app inserts; the predictor handles them on its next run.
  await sql`
    CREATE TABLE IF NOT EXISTS predictor_requests (
      id BIGSERIAL PRIMARY KEY,
      kind TEXT NOT NULL CHECK (kind IN ('retrain')),
      requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      started_at TIMESTAMPTZ,
      done_at TIMESTAMPTZ,
      result JSONB
    )`;
  await sql`CREATE INDEX IF NOT EXISTS predictor_requests_pending_idx ON predictor_requests (requested_at) WHERE done_at IS NULL`;
}

async function predictionEnabled(): Promise<boolean> {
  return (await getSettings()).prediction_enabled;
}

// Adds `live` to every active session. Demo sessions always get the baseline (the predictor only
// handles real clips); ended sessions keep live: null.
export async function attachLive<T extends { id: string; ended_at: Date | null; is_demo: boolean; dry_at: Date; live?: Live | null }>(
  sql: any, sessions: T[],
): Promise<T[]> {
  const active = sessions.filter((s) => !s.ended_at);
  if (!active.length) return sessions;
  const real = active.filter((s) => !s.is_demo).map((s) => s.id);
  const rows: PredictionRow[] = real.length ? await sql`
    SELECT DISTINCT ON (session_id) session_id, created_at, method, scenario, eta_at, progress
    FROM session_predictions WHERE shown AND session_id IN ${sql(real)}
    ORDER BY session_id, created_at DESC` : [];
  const enabled = await predictionEnabled();
  const now = Date.now();
  for (const s of active) {
    const row = s.is_demo ? null : rows.find((r) => r.session_id === s.id) ?? null;
    s.live = liveOf(s.dry_at, row, enabled, now);
  }
  return sessions;
}

// The prediction history of one session (newest last) and the newest shown curve.
export async function predictionHistory(sessionId: string) {
  const sql = database();
  const history = await sql`
    SELECT created_at, method, shown, scenario, eta_at, progress, model_version
    FROM session_predictions WHERE session_id = ${sessionId}::uuid ORDER BY created_at`;
  const curve = await sql`
    SELECT created_at, method, curve FROM session_predictions
    WHERE session_id = ${sessionId}::uuid AND shown AND curve IS NOT NULL ORDER BY created_at DESC LIMIT 1`;
  return {
    history: history.map((r: any) => ({ ...r, progress: r.progress == null ? null : Number(r.progress) })),
    curve: curve[0] ? { created_at: curve[0].created_at, method: curve[0].method, ...curve[0].curve } : null,
  };
}

// Whether predictions are on, whether the predictor is running, and the active models.
export async function predictorStatus() {
  const sql = database();
  const status = (await sql`SELECT updated_at, info FROM predictor_status WHERE id = 1`)[0] ?? null;
  const models = await sql`
    SELECT method, version, trained_at, n_sessions, n_garments, cv_mae_h FROM predict_models WHERE active ORDER BY method`;
  const requests = await sql`
    SELECT id, kind, requested_at, started_at, done_at, result FROM predictor_requests ORDER BY requested_at DESC LIMIT 5`;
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

// Asks the predictor to retrain on its next run (about a minute). A request still waiting is reused,
// so pressing the button twice does not train twice.
export async function requestRetrain() {
  const sql = database();
  return await sql.begin(async (tx: any) => {
    await tx`LOCK TABLE predictor_requests IN SHARE ROW EXCLUSIVE MODE`;
    const pending = await tx`
      SELECT id, kind, requested_at, started_at, done_at, result FROM predictor_requests
      WHERE kind = 'retrain' AND done_at IS NULL ORDER BY requested_at LIMIT 1`;
    if (pending.length) return { request: pending[0], created: false };
    const rows = await tx`
      INSERT INTO predictor_requests (kind) VALUES ('retrain')
      RETURNING id, kind, requested_at, started_at, done_at, result`;
    return { request: rows[0], created: true };
  });
}
