// A garment's dry weight, the input that makes the live prediction accurate for a new garment
// (with it the predictor can use the EKF; without it only the random forest).
//
// Stored WITH the clip, in grams, so it compares directly with the dry plateau of a record:
//   'clip'  : the dry garment hung on a clip; the clip's latest reading in grams (most accurate,
//             and never too light, which the EKF is sensitive to)
//   'manual': grams from a kitchen scale (garment only) + that clip's clip_weight_g
import { dbClient } from '../db/client';
import { HttpError, num } from './drying';
import { CLIP_STALE_MS, isUuid } from './store';
import { clipScales, countToGram, scaleAt } from './weight';

export type DryWeightBody = { source: 'clip'; clip_id: string } | { source: 'manual'; clip_id: string; grams: number };

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

// Pure.
export function parseDryWeight(body: unknown): DryWeightBody {
  if (!isObject(body)) throw new HttpError(400, '內容必須是 JSON 物件');
  const extra = Object.keys(body).filter((key) => !['source', 'clip_id', 'grams'].includes(key));
  if (extra.length) throw new HttpError(400, `不支援的欄位：${extra.join(', ')}`);
  if (!isUuid(body.clip_id)) throw new HttpError(400, '欄位 clip_id 必須是衣夾的 UUID');
  if (body.source === 'clip') {
    if (body.grams !== undefined) throw new HttpError(400, '用衣夾量時不用填 grams');
    return { source: 'clip', clip_id: body.clip_id };
  }
  if (body.source === 'manual') {
    const g = body.grams;
    if (!(typeof g === 'number' && Number.isFinite(g) && g > 0 && g < 5000)) throw new HttpError(400, '欄位 grams 必須是 0～5000 公克');
    return { source: 'manual', clip_id: body.clip_id, grams: g };
  }
  throw new HttpError(400, 'source 必須是 clip 或 manual');
}

function database() {
  if (!dbClient.isConnected()) throw new Error('Database unavailable');
  return dbClient.sql;
}

// The clip's weight reading now (grams): its newest reading, which must be recent.
async function clipGramsNow(sql: any, clipId: string, now: Date): Promise<number> {
  const rows = await sql`
    SELECT timestamp, hx711_raw FROM clothes_raw WHERE clip_id = ${clipId}::uuid ORDER BY timestamp DESC, id DESC LIMIT 1`;
  const last = rows[0];
  if (!last || now.getTime() - new Date(last.timestamp).getTime() > CLIP_STALE_MS) {
    throw new HttpError(409, '這支衣夾目前沒有在送資料，量不到重量');
  }
  const scale = scaleAt(await clipScales(clipId), new Date(last.timestamp).getTime());
  if (!scale) throw new HttpError(409, '這支衣夾還沒有重量校正，請先在衣夾詳細頁設定');
  const grams = countToGram(last.hx711_raw, scale);
  if (grams === null) throw new HttpError(409, '衣夾最新的重量讀值失敗，請稍後再量');
  return grams;
}

export async function setDryWeight(garmentId: string, body: DryWeightBody, now: Date) {
  if (!isUuid(garmentId)) throw new HttpError(404, '找不到這件衣物');
  const sql = database();
  const garment = (await sql`SELECT is_demo FROM garments WHERE id = ${garmentId}::uuid`)[0];
  if (!garment) throw new HttpError(404, '找不到這件衣物');
  if (garment.is_demo) throw new HttpError(400, '示範衣物沒有實際的衣夾可以量乾重');
  const clip = (await sql`SELECT is_demo, clip_weight_g FROM clips WHERE id = ${body.clip_id}::uuid`)[0];
  if (!clip) throw new HttpError(404, '找不到這支衣夾');
  if (clip.is_demo) throw new HttpError(400, '示範衣夾沒有實際的重量讀值');
  let grams: number;
  if (body.source === 'clip') {
    // A garment drying on the clip would be weighed wet.
    const busy = await sql`SELECT 1 FROM drying_sessions WHERE clip_id = ${body.clip_id}::uuid AND ended_at IS NULL`;
    if (busy.length) throw new HttpError(409, '這支衣夾正在晾衣，量到的不是乾重');
    grams = await clipGramsNow(sql, body.clip_id, now);
    if (!(grams > 1)) throw new HttpError(409, `衣夾目前只量到 ${grams.toFixed(1)} g，請先把乾的衣物掛上去`);
  } else {
    if (clip.clip_weight_g == null) throw new HttpError(409, '這支衣夾還沒設定夾子重量，請改用衣夾量，或先在衣夾詳細頁設定');
    grams = body.grams + Number(clip.clip_weight_g);
  }
  const rows = await sql`
    UPDATE garments SET dry_weight_g = ${grams}, dry_weight_source = ${body.source}, dry_weight_at = ${now}, updated_at = now()
    WHERE id = ${garmentId}::uuid
    RETURNING id, dry_weight_g, dry_weight_source, dry_weight_at`;
  return { ...rows[0], dry_weight_g: num(rows[0].dry_weight_g) };
}

export async function clearDryWeight(garmentId: string) {
  if (!isUuid(garmentId)) throw new HttpError(404, '找不到這件衣物');
  const rows = await database()`
    UPDATE garments SET dry_weight_g = NULL, dry_weight_source = NULL, dry_weight_at = NULL, updated_at = now()
    WHERE id = ${garmentId}::uuid RETURNING id`;
  if (!rows.length) throw new HttpError(404, '找不到這件衣物');
}
