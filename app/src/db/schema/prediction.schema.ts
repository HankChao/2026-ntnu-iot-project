// Live drying predictions, written by the Python predictor service (predictor/).
// The app only creates these tables and reads them; the predictor writes session_predictions,
// session_labels, predict_models and predictor_status. Copy in db/migrations/014_prediction.sql.
// Needs drying_sessions, garments and clips (ensureDryingSchema) first.
import { dbClient, schemaReady } from '../client';
import { DbUnavailableError } from '../../lib/errors';

export async function ensurePredictionSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new DbUnavailableError();
  const sql = dbClient.sql;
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
  schemaReady.prediction = true;
}
