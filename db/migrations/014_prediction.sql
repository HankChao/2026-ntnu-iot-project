-- Applied automatically by app/src/db/schema/prediction.schema.ts (ensurePredictionSchema) at startup.
-- Live drying predictions: the predictor service (iot_server/predictor) writes session_predictions,
-- session_labels, predict_models and predictor_status; the app only reads them.

-- Dry weight of the garment WITH the clip (grams), comparable to a record's dry plateau.
ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_g DOUBLE PRECISION CHECK (dry_weight_g > 0 AND dry_weight_g < 10000);
ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_source TEXT CHECK (dry_weight_source IN ('clip', 'manual'));
ALTER TABLE garments ADD COLUMN IF NOT EXISTS dry_weight_at TIMESTAMPTZ;
-- Weight of the clip itself, added to a typed-in dry weight.
ALTER TABLE clips ADD COLUMN IF NOT EXISTS clip_weight_g DOUBLE PRECISION CHECK (clip_weight_g >= 0 AND clip_weight_g < 1000);

CREATE TABLE IF NOT EXISTS session_predictions (
  id BIGSERIAL PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES drying_sessions(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  method TEXT NOT NULL,                 -- 'ekf', 'rf', ... (predictor/src/predictor/methods)
  shown BOOLEAN NOT NULL,               -- false: shadow method, stored for comparison only
  scenario TEXT CHECK (scenario IN ('H', 'N1', 'N0')),
  eta_at TIMESTAMPTZ NOT NULL,
  progress DOUBLE PRECISION CHECK (progress BETWEEN 0 AND 1),
  curve JSONB,                          -- {past_t_h, past_w, future_t_h, future_w}, hours since started_at
  model_version TEXT
);
CREATE INDEX IF NOT EXISTS session_predictions_session_idx ON session_predictions (session_id, created_at DESC);

-- Offline truth of a finished 'dry' session; deleted by the app when the record's times change.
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
);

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
);
CREATE UNIQUE INDEX IF NOT EXISTS predict_models_active_idx ON predict_models (method) WHERE active;

CREATE TABLE IF NOT EXISTS predictor_status (
  id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  info JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Requests from the website to the predictor (e.g. retrain now). The app inserts; the predictor picks
-- up rows without done_at on its next run and writes started_at / done_at / result.
CREATE TABLE IF NOT EXISTS predictor_requests (
  id BIGSERIAL PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('retrain')),
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  done_at TIMESTAMPTZ,
  result JSONB
);
CREATE INDEX IF NOT EXISTS predictor_requests_pending_idx ON predictor_requests (requested_at) WHERE done_at IS NULL;
