// Tables of the predictor service (session_predictions, session_labels, predict_models,
// predictor_status, predictor_requests) and the dry-weight columns of garments and clips.
// The app only reads what the predictor writes; it writes dry weights and retrain requests.
import { requireSql, type Sql } from '../client';

export interface PredictionRow {
  session_id: string; created_at: Date; method: string; scenario: string | null; eta_at: Date; progress: number | null;
}

// The newest shown prediction of each of these sessions.
export async function latestShownPredictions(sessionIds: string[], sql: Sql = requireSql('prediction')): Promise<PredictionRow[]> {
  if (!sessionIds.length) return [];
  return sql`
    SELECT DISTINCT ON (session_id) session_id, created_at, method, scenario, eta_at, progress
    FROM session_predictions WHERE shown AND session_id IN ${sql(sessionIds)}
    ORDER BY session_id, created_at DESC`;
}

// Every prediction of one session (oldest first) and the newest shown curve.
export async function predictionsOfSession(sessionId: string) {
  const sql = requireSql('prediction');
  const history = await sql`
    SELECT created_at, method, shown, scenario, eta_at, progress, model_version
    FROM session_predictions WHERE session_id = ${sessionId}::uuid ORDER BY created_at`;
  const curve = await sql`
    SELECT created_at, method, curve FROM session_predictions
    WHERE session_id = ${sessionId}::uuid AND shown AND curve IS NOT NULL ORDER BY created_at DESC LIMIT 1`;
  return { history, curve: curve[0] ?? null };
}

export async function predictorStatusRows() {
  const sql = requireSql('prediction');
  const status = (await sql`SELECT updated_at, info FROM predictor_status WHERE id = 1`)[0] ?? null;
  const models = await sql`
    SELECT method, version, trained_at, n_sessions, n_garments, cv_mae_h FROM predict_models WHERE active ORDER BY method`;
  const requests = await sql`
    SELECT id, kind, requested_at, started_at, done_at, result FROM predictor_requests ORDER BY requested_at DESC LIMIT 5`;
  return { status, models, requests };
}

// A retrain request still waiting is reused, so pressing the button twice does not train twice.
export async function insertRetrainRequest() {
  return requireSql('prediction').begin(async (tx: Sql) => {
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

// Other times mean other readings: the predictor labels the record again.
export async function deleteSessionLabel(tx: Sql, sessionId: string) {
  await tx`DELETE FROM session_labels WHERE session_id = ${sessionId}::uuid`;
}

// ===== Dry weight =====
export async function garmentDemoFlag(garmentId: string): Promise<boolean | null> {
  const rows = await requireSql('prediction')`SELECT is_demo FROM garments WHERE id = ${garmentId}::uuid`;
  return rows.length ? rows[0].is_demo : null;
}

export async function clipForDryWeight(clipId: string) {
  const rows = await requireSql('prediction')`SELECT is_demo, clip_weight_g FROM clips WHERE id = ${clipId}::uuid`;
  return (rows[0] ?? null) as { is_demo: boolean; clip_weight_g: number | string | null } | null;
}

export async function clipHasActiveSession(clipId: string): Promise<boolean> {
  const rows = await requireSql('prediction')`SELECT 1 FROM drying_sessions WHERE clip_id = ${clipId}::uuid AND ended_at IS NULL`;
  return rows.length > 0;
}

export async function newestClipReading(clipId: string) {
  const rows = await requireSql('prediction')`
    SELECT timestamp, hx711_raw FROM clothes_raw WHERE clip_id = ${clipId}::uuid ORDER BY timestamp DESC, id DESC LIMIT 1`;
  return (rows[0] ?? null) as { timestamp: Date; hx711_raw: number | null } | null;
}

export async function setGarmentDryWeight(garmentId: string, grams: number, source: 'clip' | 'manual', at: Date) {
  const rows = await requireSql('prediction')`
    UPDATE garments SET dry_weight_g = ${grams}, dry_weight_source = ${source}, dry_weight_at = ${at}, updated_at = now()
    WHERE id = ${garmentId}::uuid
    RETURNING id, dry_weight_g, dry_weight_source, dry_weight_at`;
  return rows[0];
}

// false when the garment does not exist.
export async function clearGarmentDryWeight(garmentId: string): Promise<boolean> {
  const rows = await requireSql('prediction')`
    UPDATE garments SET dry_weight_g = NULL, dry_weight_source = NULL, dry_weight_at = NULL, updated_at = now()
    WHERE id = ${garmentId}::uuid RETURNING id`;
  return rows.length > 0;
}

// ===== Change detection (services/clothes/predictionWatch.ts) =====
// What the website shows from the predictor's tables, reduced to a few values that change whenever
// something on screen would: the newest shown prediction, how many active sessions have a fresh one
// (a session falls back to the starting estimate when its prediction gets old), the switch in the
// settings, the predictor's heartbeat and the newest change to a retrain request.
export async function predictionSignature(liveMaxAgeMs: number) {
  const rows = await requireSql('prediction')`
    SELECT
      (SELECT max(created_at) FROM session_predictions WHERE shown) AS last_prediction,
      (SELECT count(*)::int FROM drying_sessions s
        WHERE s.ended_at IS NULL AND NOT s.is_demo AND EXISTS (
          SELECT 1 FROM session_predictions p WHERE p.session_id = s.id AND p.shown
            AND p.created_at > now() - make_interval(secs => ${liveMaxAgeMs / 1000})
        )) AS fresh_sessions,
      (SELECT value::text FROM app_settings WHERE key = 'prediction_enabled') AS enabled,
      (SELECT updated_at FROM predictor_status WHERE id = 1) AS status_updated,
      (SELECT max(greatest(requested_at, coalesce(started_at, requested_at), coalesce(done_at, requested_at)))
        FROM predictor_requests) AS last_request`;
  return rows[0] as {
    last_prediction: Date | null; fresh_sessions: number; enabled: string | null; status_updated: Date | null; last_request: Date | null;
  };
}
