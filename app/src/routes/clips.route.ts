// /api/v1/clothes/clips: per-clip settings and calibrations (dividers, scales).
import { Hono } from 'hono';
import { includeDemo, jsonBody } from '../lib/validation';
import { unavailable, type AppEnv } from '../middleware/error';
import { deleteClip, listClips, updateClip } from '../services/clothes/drying.service';
import { parseClipPatch } from '../services/clothes/drying.validation';
import { addDivider, deleteDivider, parseDivider } from '../services/clothes/resistance';
import { addScale, deleteScale, parseScale } from '../services/clothes/weight';

export const clipsRoute = new Hono<AppEnv>();

clipsRoute.get('/', unavailable('資料庫無法讀取，衣夾清單暫時不可用'), async (c) =>
  c.json({ success: true, clips: await listClips(includeDemo(c)) }));

clipsRoute.patch('/:id', unavailable('資料庫無法寫入，衣夾設定沒有儲存'), async (c) => {
  const patch = parseClipPatch(await jsonBody(c));
  return c.json({ success: true, clip: await updateClip(c.req.param('id'), patch) });
});

// Divider resistor settings, used to show the ADS1115 reading as ohms. Each applies from `since` on.
clipsRoute.post('/:id/dividers', unavailable('資料庫無法寫入，分壓電阻設定沒有儲存'), async (c) => {
  const divider = parseDivider(await jsonBody(c), new Date());
  return c.json({ success: true, dividers: await addDivider(c.req.param('id'), divider) }, 201);
});

clipsRoute.delete('/:id/dividers/:dividerId', unavailable('資料庫無法寫入，分壓電阻設定沒有刪除'), async (c) =>
  c.json({ success: true, dividers: await deleteDivider(c.req.param('id'), c.req.param('dividerId')) }));

// HX711 calibration (empty-hook reading and counts per gram), used to show the weight in grams.
clipsRoute.post('/:id/scales', unavailable('資料庫無法寫入，重量校正沒有儲存'), async (c) => {
  const scale = parseScale(await jsonBody(c), new Date());
  return c.json({ success: true, scales: await addScale(c.req.param('id'), scale) }, 201);
});

clipsRoute.delete('/:id/scales/:scaleId', unavailable('資料庫無法寫入，重量校正沒有刪除'), async (c) =>
  c.json({ success: true, scales: await deleteScale(c.req.param('id'), c.req.param('scaleId')) }));

// Only demo clips can be removed (with their demo sessions).
clipsRoute.delete('/:id', unavailable('資料庫無法寫入，衣夾沒有移除'), async (c) => {
  await deleteClip(c.req.param('id'));
  return c.json({ success: true });
});
