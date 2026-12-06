// garments: the garment library. Functions that take `tx` run inside the caller's transaction.
import { requireSql, type Sql } from '../client';

export type GarmentFields = { name: string; style: string; color: string; material: string };

// The dry-weight columns and session_labels come from db/schema/prediction.schema.ts.
export async function listGarments(includeDemo: boolean) {
  return requireSql('prediction')`
    SELECT g.id, g.name, g.style, g.color, g.material, g.is_demo, g.created_at, g.updated_at,
      g.dry_weight_g, g.dry_weight_source, g.dry_weight_at,
      (SELECT count(*)::int FROM drying_sessions s WHERE s.garment_id = g.id AND s.outcome = 'dry') AS dry_count,
      -- Records the predictor could label (a dry plateau was measured): with one, the EKF can be used.
      (SELECT count(*)::int FROM drying_sessions s JOIN session_labels l ON l.session_id = s.id
        WHERE s.garment_id = g.id AND l.valid) AS valid_records,
      (SELECT count(*)::int FROM drying_sessions s WHERE s.garment_id = g.id) AS session_count,
      EXISTS (SELECT 1 FROM drying_sessions s WHERE s.garment_id = g.id AND s.ended_at IS NULL) AS busy
    FROM garments g WHERE ${includeDemo} OR NOT g.is_demo ORDER BY g.is_demo, g.created_at, g.id`;
}

// Names repeat neither among real nor among demo rows (case and surrounding spaces ignored).
export async function garmentNameTaken(tx: Sql, name: string, isDemo: boolean, exceptId: string | null = null): Promise<boolean> {
  const rows = await tx`SELECT 1 FROM garments WHERE lower(name) = lower(${name}) AND is_demo = ${isDemo} AND id IS DISTINCT FROM ${exceptId}::uuid`;
  return rows.length > 0;
}

export async function insertGarmentRow(tx: Sql, draft: GarmentFields, isDemo: boolean) {
  const rows = await tx`
    INSERT INTO garments (name, style, color, material, is_demo)
    VALUES (${draft.name}, ${draft.style}, ${draft.color}, ${draft.material}, ${isDemo})
    RETURNING id, name, style, color, material, is_demo, created_at, updated_at`;
  return rows[0];
}

export async function findGarment(tx: Sql, id: string) {
  const rows = await tx`SELECT id, material, is_demo FROM garments WHERE id = ${id}::uuid`;
  return (rows[0] ?? null) as { id: string; material: string; is_demo: boolean } | null;
}

export async function lockGarment(tx: Sql, id: string) {
  const rows = await tx`SELECT name, style, color, material, is_demo FROM garments WHERE id = ${id}::uuid FOR UPDATE`;
  return (rows[0] ?? null) as (GarmentFields & { is_demo: boolean }) | null;
}

export async function updateGarmentRow(tx: Sql, id: string, next: GarmentFields) {
  const rows = await tx`
    UPDATE garments SET name = ${next.name}, style = ${next.style}, color = ${next.color}, material = ${next.material}, updated_at = now()
    WHERE id = ${id}::uuid
    RETURNING id, name, style, color, material, is_demo, created_at, updated_at, dry_weight_g, dry_weight_source, dry_weight_at`;
  return rows[0];
}

export async function sessionCountOfGarment(tx: Sql, id: string): Promise<number> {
  const rows = await tx`SELECT count(*)::int AS n FROM drying_sessions WHERE garment_id = ${id}::uuid`;
  return rows[0].n;
}

export async function deleteGarmentRow(tx: Sql, id: string) {
  await tx`DELETE FROM garments WHERE id = ${id}::uuid`;
}
