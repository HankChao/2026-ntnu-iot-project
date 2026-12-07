// drying_sessions. A session with ended_at NULL is still drying; once ended it is a record ('dry' or
// 'early'). Functions that take `tx` run inside the caller's transaction.
import { requireSql, type Sql } from '../client';
import type { Live } from '../../services/clothes/livePrediction';

const MIN = 60000;

type SessionRow = {
  id: string; clip_id: string; garment_id: string; started_at: Date; predicted_min: number;
  ended_at: Date | null; outcome: 'dry' | 'early' | null; actual_min: number | null; is_demo: boolean; demo_seed: number | null;
  g_name: string; g_style: string; g_color: string; g_material: string;
};

// The API shape of a session: its garment nested, and when it is predicted to be dry.
function sessionOut(row: SessionRow) {
  const started = new Date(row.started_at);
  return {
    // Live prediction (services/clothes/livePrediction.ts): filled in for active sessions, null for records.
    live: null as Live | null,
    id: row.id, clip_id: row.clip_id, garment_id: row.garment_id, started_at: started,
    predicted_min: row.predicted_min, dry_at: new Date(started.getTime() + row.predicted_min * MIN),
    ended_at: row.ended_at, outcome: row.outcome, actual_min: row.actual_min, is_demo: row.is_demo, demo_seed: row.demo_seed ?? null,
    garment: { id: row.garment_id, name: row.g_name, style: row.g_style, color: row.g_color, material: row.g_material },
  };
}
export type Session = ReturnType<typeof sessionOut>;

export async function activeSessions(includeDemo: boolean, sql: Sql = requireSql('drying')): Promise<Session[]> {
  const rows: SessionRow[] = await sql`
    SELECT s.id, s.clip_id, s.garment_id, s.started_at, s.predicted_min, s.ended_at, s.outcome, s.actual_min, s.is_demo, s.demo_seed,
      g.name AS g_name, g.style AS g_style, g.color AS g_color, g.material AS g_material
    FROM drying_sessions s JOIN garments g ON g.id = s.garment_id
    WHERE s.ended_at IS NULL AND (${includeDemo} OR NOT s.is_demo) ORDER BY s.started_at`;
  return rows.map(sessionOut);
}

export async function sessionById(id: string, sql: Sql = requireSql('drying')): Promise<Session | null> {
  const rows: SessionRow[] = await sql`
    SELECT s.id, s.clip_id, s.garment_id, s.started_at, s.predicted_min, s.ended_at, s.outcome, s.actual_min, s.is_demo, s.demo_seed,
      g.name AS g_name, g.style AS g_style, g.color AS g_color, g.material AS g_material
    FROM drying_sessions s JOIN garments g ON g.id = s.garment_id
    WHERE s.id = ${id}::uuid`;
  return rows[0] ? sessionOut(rows[0]) : null;
}

// Ended sessions that started in [from, to], newest first, and how many there are in total.
export async function listRecords(from: Date, to: Date, limit: number, includeDemo: boolean) {
  const sql = requireSql('drying');
  const rows: SessionRow[] = await sql`
    SELECT s.id, s.clip_id, s.garment_id, s.started_at, s.predicted_min, s.ended_at, s.outcome, s.actual_min, s.is_demo, s.demo_seed,
      g.name AS g_name, g.style AS g_style, g.color AS g_color, g.material AS g_material
    FROM drying_sessions s JOIN garments g ON g.id = s.garment_id
    WHERE s.ended_at IS NOT NULL AND s.started_at >= ${from} AND s.started_at <= ${to} AND (${includeDemo} OR NOT s.is_demo)
    ORDER BY s.started_at DESC, s.id DESC LIMIT ${limit}`;
  const total = await sql`
    SELECT count(*)::int AS total FROM drying_sessions
    WHERE ended_at IS NOT NULL AND started_at >= ${from} AND started_at <= ${to} AND (${includeDemo} OR NOT is_demo)`;
  return { records: rows.map(sessionOut), total: total[0].total as number };
}

// actual_min of this garment's sessions that ended as 'dry' (the input of the prediction).
export async function dryMinutesOfGarment(tx: Sql, garmentId: string): Promise<number[]> {
  const rows = await tx`SELECT actual_min FROM drying_sessions WHERE garment_id = ${garmentId}::uuid AND outcome = 'dry'`;
  return rows.map((row: { actual_min: number }) => row.actual_min);
}

export async function insertSession(tx: Sql, session: {
  clip_id: string; garment_id: string; started_at: Date; predicted_min: number; is_demo: boolean; demo_seed: number | null;
}): Promise<string> {
  const rows = await tx`
    INSERT INTO drying_sessions (clip_id, garment_id, started_at, predicted_min, is_demo, demo_seed)
    VALUES (${session.clip_id}::uuid, ${session.garment_id}::uuid, ${session.started_at}, ${session.predicted_min}, ${session.is_demo}, ${session.demo_seed})
    RETURNING id`;
  return rows[0].id;
}

export async function lockSession(tx: Sql, id: string) {
  const rows = await tx`
    SELECT clip_id, garment_id, started_at, ended_at, outcome, is_demo FROM drying_sessions WHERE id = ${id}::uuid FOR UPDATE`;
  return (rows[0] ?? null) as {
    clip_id: string; garment_id: string; started_at: Date; ended_at: Date | null; outcome: 'dry' | 'early' | null; is_demo: boolean;
  } | null;
}

export async function setSessionGarment(tx: Sql, id: string, garmentId: string, predictedMin?: number) {
  if (predictedMin === undefined) {
    await tx`UPDATE drying_sessions SET garment_id = ${garmentId}::uuid WHERE id = ${id}::uuid`;
  } else {
    await tx`UPDATE drying_sessions SET garment_id = ${garmentId}::uuid, predicted_min = ${predictedMin} WHERE id = ${id}::uuid`;
  }
}

export async function endSessionRow(tx: Sql, id: string, endedAt: Date, outcome: 'dry' | 'early', actualMin: number | null) {
  await tx`UPDATE drying_sessions SET ended_at = ${endedAt}, outcome = ${outcome}, actual_min = ${actualMin} WHERE id = ${id}::uuid`;
}

export async function setSessionTimes(tx: Sql, id: string, start: Date, end: Date, actualMin: number | null) {
  await tx`UPDATE drying_sessions SET started_at = ${start}, ended_at = ${end}, actual_min = ${actualMin} WHERE id = ${id}::uuid`;
}

export async function deleteSessionRow(tx: Sql, id: string) {
  await tx`DELETE FROM drying_sessions WHERE id = ${id}::uuid`;
}
