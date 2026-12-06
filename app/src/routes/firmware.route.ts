// /api/v1/clothes/firmware: upload an ESP32 image, roll it out to clips, and serve it to them.
import { Hono } from 'hono';
import { HttpError } from '../lib/errors';
import { jsonBody } from '../lib/validation';
import { unavailable, type AppEnv } from '../middleware/error';
import {
  FIRMWARE_MAX_BYTES, cancelFirmwareJob, firmwareImageData, firmwareState, parseFirmwareImage, parseRolloutTarget,
  saveFirmwareImage, startRollout,
} from '../services/clothes/firmware.service';

export const firmwareRoute = new Hono<AppEnv>();

// Images (without their bytes), recent jobs and what each clip says it runs.
firmwareRoute.get('/', unavailable('資料庫無法讀取，韌體資料暫時不可用'), async (c) =>
  c.json({ success: true, max_bytes: FIRMWARE_MAX_BYTES, ...await firmwareState() }));

// multipart/form-data with one field: file.
firmwareRoute.post('/', unavailable('資料庫無法寫入，韌體沒有儲存'), async (c) => {
  if (Number(c.req.header('Content-Length') || 0) > FIRMWARE_MAX_BYTES + 65536) throw new HttpError(400, '韌體檔太大');
  let file: unknown;
  try { file = (await c.req.parseBody()).file; } catch { throw new HttpError(400, '請用 multipart/form-data 上傳 file 欄位'); }
  if (!(file instanceof File)) throw new HttpError(400, '請用 multipart/form-data 上傳 file 欄位');
  if (file.size > FIRMWARE_MAX_BYTES) throw new HttpError(400, '韌體檔太大');
  const bytes = new Uint8Array(await file.arrayBuffer());
  parseFirmwareImage(bytes);  // reject a bad file before the database is involved
  return c.json({ success: true, image: await saveFirmwareImage(file.name, bytes) }, 201);
});

firmwareRoute.post('/:id/rollout', unavailable('資料庫或 MQTT 無法使用，沒有開始更新'), async (c) => {
  const target = parseRolloutTarget(await jsonBody(c));
  return c.json({ success: true, ...await startRollout(c.req.param('id'), target) });
});

firmwareRoute.post('/jobs/:id/cancel', unavailable('資料庫無法寫入，沒有取消'), async (c) => {
  await cancelFirmwareJob(c.req.param('id'));
  return c.json({ success: true });
});

// Called by the clip itself (no login session): the token from its OTA command is the credential.
firmwareRoute.get('/:id/image', unavailable('資料庫無法讀取'), async (c) => {
  const data = await firmwareImageData(c.req.param('id'), c.req.query('token') ?? '');
  if (!data) return c.json({ success: false, error: '找不到韌體或 token 不正確' }, 404);
  return new Response(data, { headers: {
    'Content-Type': 'application/octet-stream', 'Content-Length': String(data.length), 'Cache-Control': 'no-store',
  } });
});
