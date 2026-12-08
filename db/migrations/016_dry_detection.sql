-- Applied automatically by app/src/db/schema/drying.schema.ts (ensureDetectionSchema) at startup.
-- Automatic dryness detection (docs/DRY-DETECTION.md).

-- A session the clip started itself has no garment until someone picks one (未指定衣物), and so no
-- baseline estimate either (picking a garment while it dries adds one). Only real sessions may lack a garment.
ALTER TABLE drying_sessions ALTER COLUMN garment_id DROP NOT NULL;
ALTER TABLE drying_sessions ALTER COLUMN predicted_min DROP NOT NULL;
ALTER TABLE drying_sessions ADD CONSTRAINT drying_sessions_garment_real_only CHECK (garment_id IS NOT NULL OR NOT is_demo);

-- When "almost dry" (stage 1) and "dry through" (stage 2) first held.
ALTER TABLE drying_sessions ADD COLUMN IF NOT EXISTS stage1_at TIMESTAMPTZ;
ALTER TABLE drying_sessions ADD COLUMN IF NOT EXISTS stage2_at TIMESTAMPTZ;

-- The hang the detection last acted on, so a deleted session is not created again from it.
ALTER TABLE clips ADD COLUMN IF NOT EXISTS auto_last_event_at TIMESTAMPTZ;

-- Notices shown on the overview after login. read_at NULL = unread.
CREATE TABLE IF NOT EXISTS drying_notices (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES drying_sessions(id) ON DELETE CASCADE,
  clip_id UUID NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('auto_start', 'stage1', 'stage2', 'auto_end')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  read_at TIMESTAMPTZ,
  UNIQUE (session_id, kind)
);
CREATE INDEX IF NOT EXISTS drying_notices_unread_idx ON drying_notices (created_at DESC) WHERE read_at IS NULL;
