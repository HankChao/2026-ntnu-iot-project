// clothes_raw: clip readings. The time is the server's arrival time, never the ESP32's.
import { requireSql, type Sql } from '../client';
import type { ClothesRaw } from '../../services/clothes/validation';

export type RawRow = { id: string; timestamp: Date | string; hx711_raw: number | null; ads1115_raw: number | null; touch_raw: number | null };

export async function insertClothesRaw(raw: ClothesRaw, receivedAt: Date, clipId: string): Promise<RawRow> {
  const rows = await requireSql('clothes')`
    INSERT INTO clothes_raw (timestamp, clip_id, hx711_raw, ads1115_raw, touch_raw)
    VALUES (${receivedAt}, ${clipId}::uuid, ${raw.hx711_raw}, ${raw.ads1115_raw}, ${raw.touch_raw})
    RETURNING id::text, timestamp, hx711_raw, ads1115_raw, touch_raw`;
  return rows[0];
}

export async function latestClothesRaw(clipId: string | null): Promise<RawRow | null> {
  if (!clipId) return null;
  const rows = await requireSql('clothes')`
    SELECT id::text, timestamp, hx711_raw, ads1115_raw, touch_raw FROM clothes_raw
    WHERE clip_id = ${clipId}::uuid ORDER BY timestamp DESC, id DESC LIMIT 1`;
  return rows[0] ?? null;
}

// Smallest whole-second bucket that keeps the range within `limit` points.
export function historyBucketSeconds(start: Date, end: Date, limit: number) {
  return Math.max(1, Math.ceil((end.getTime() - start.getTime()) / 1000 / limit));
}

// Raw readings in [start, end] when there are at most `limit`; otherwise each sensor averaged per time
// bucket so the whole range stays visible. A bucket whose readings are all null stays null (read
// failure), it is not shown as 0.
// The range is read once: a bounded count (it stops after limit + 1 rows of the
// clothes_raw_clip_time_idx index) decides which of the two queries runs, so a long range is no
// longer read raw first and then read again to be averaged.
export async function clothesHistory(start: Date, end: Date, limit: number, clipId: string | null) {
  if (!clipId) return { records: [] as RawRow[], truncated: false, bucket_seconds: 0 };
  const sql = requireSql('clothes');
  const [{ n }] = await sql`
    SELECT count(*)::int AS n FROM (
      SELECT 1 FROM clothes_raw
      WHERE clip_id = ${clipId}::uuid AND timestamp >= ${start} AND timestamp <= ${end}
      LIMIT ${limit + 1}
    ) bounded`;
  if (n <= limit) {
    const records: RawRow[] = await sql`
      SELECT id::text, timestamp, hx711_raw, ads1115_raw, touch_raw FROM clothes_raw
      WHERE clip_id = ${clipId}::uuid AND timestamp >= ${start} AND timestamp <= ${end}
      ORDER BY timestamp, id`;
    return { records, truncated: false, bucket_seconds: 0 };
  }
  const bucket = historyBucketSeconds(start, end, limit);
  const records: RawRow[] = await sql`
    SELECT min(id)::text AS id,
      to_timestamp(floor(extract(epoch FROM timestamp) / ${bucket}) * ${bucket}) AS timestamp,
      round(avg(hx711_raw))::integer AS hx711_raw,
      round(avg(ads1115_raw))::integer AS ads1115_raw,
      round(avg(touch_raw))::integer AS touch_raw
    FROM clothes_raw
    WHERE clip_id = ${clipId}::uuid AND timestamp >= ${start} AND timestamp <= ${end}
    GROUP BY 2 ORDER BY 2 LIMIT ${limit}`;
  return { records, truncated: false, bucket_seconds: bucket };
}

// One page of raw (never averaged) rows in time order, after the last row of the previous page.
export async function clothesRawPage(
  clipId: string, start: Date, end: Date, pageSize: number, after: { timestamp: Date | string; id: string } | null,
): Promise<RawRow[]> {
  const sql = requireSql('clothes');
  return after
    ? sql`
      SELECT id::text, timestamp, hx711_raw, ads1115_raw, touch_raw FROM clothes_raw
      WHERE clip_id = ${clipId}::uuid AND timestamp <= ${end} AND (timestamp, id) > (${new Date(after.timestamp)}, ${after.id}::bigint)
      ORDER BY timestamp, id LIMIT ${pageSize}`
    : sql`
      SELECT id::text, timestamp, hx711_raw, ads1115_raw, touch_raw FROM clothes_raw
      WHERE clip_id = ${clipId}::uuid AND timestamp >= ${start} AND timestamp <= ${end}
      ORDER BY timestamp, id LIMIT ${pageSize}`;
}

// One row per minute for the dryness detection (services/clothes/dryWatch.ts): the median of each
// sensor's raw counts in that minute (percentile_cont(0.5): the mean of the two middle values when
// there is an even number, like pandas), HX711 read failures (below failBelow) left out. Minutes are
// on the server's arrival time.
export async function minuteReadings(sql: Sql, clipId: string, from: Date, to: Date, failBelow: number) {
  const rows = await sql`
    SELECT date_trunc('minute', timestamp) AS minute,
      percentile_cont(0.5) WITHIN GROUP (ORDER BY hx711_raw) FILTER (WHERE hx711_raw >= ${failBelow}) AS hx711_raw,
      percentile_cont(0.5) WITHIN GROUP (ORDER BY ads1115_raw) AS ads1115_raw,
      percentile_cont(0.5) WITHIN GROUP (ORDER BY touch_raw) AS touch_raw
    FROM clothes_raw
    WHERE clip_id = ${clipId}::uuid AND timestamp >= ${from} AND timestamp <= ${to}
    GROUP BY 1 ORDER BY 1`;
  const num = (v: unknown) => (v === null || v === undefined ? null : Number(v));
  return rows.map((r: any) => ({
    time: new Date(r.minute).getTime(), hx711_raw: num(r.hx711_raw), ads1115_raw: num(r.ads1115_raw), touch_raw: num(r.touch_raw),
  }));
}
