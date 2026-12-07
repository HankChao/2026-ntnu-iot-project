// /api/v1/clothes/garments: the garment library.
import { Hono } from 'hono';
import { includeDemo, jsonBody } from '../lib/validation';
import { unavailable, type AppEnv } from '../middleware/error';
import { createGarment, deleteGarment, listGarments, updateGarment } from '../services/clothes/drying.service';
import { parseGarment, parseNewGarment } from '../services/clothes/drying.validation';
import { clearDryWeight, parseDryWeight, setDryWeight } from '../services/clothes/dryWeight';

export const garmentsRoute = new Hono<AppEnv>();

garmentsRoute.get('/', unavailable('資料庫無法讀取，衣物庫暫時不可用'), async (c) =>
  c.json({ success: true, garments: await listGarments(includeDemo(c)) }));

garmentsRoute.post('/', unavailable('資料庫無法寫入，衣物沒有新增'), async (c) => {
  const { draft, isDemo } = parseNewGarment(await jsonBody(c));
  return c.json({ success: true, garment: await createGarment(draft, isDemo) }, 201);
});

garmentsRoute.patch('/:id', unavailable('資料庫無法寫入，衣物沒有更新'), async (c) => {
  const patch = parseGarment(await jsonBody(c), true);
  return c.json({ success: true, garment: await updateGarment(c.req.param('id'), patch) });
});

// Dry weight (with the clip), which lets the predictor use the EKF for a new garment.
// { source: 'clip', clip_id } reads the clip now; { source: 'manual', clip_id, grams } adds the clip's weight.
garmentsRoute.post('/:id/dry-weight', unavailable('資料庫無法寫入，乾重沒有儲存'), async (c) => {
  const body = parseDryWeight(await jsonBody(c));
  return c.json({ success: true, garment: await setDryWeight(c.req.param('id'), body, new Date()) });
});

garmentsRoute.delete('/:id/dry-weight', unavailable('資料庫無法寫入，乾重沒有清除'), async (c) => {
  await clearDryWeight(c.req.param('id'));
  return c.json({ success: true });
});

// Only garments without any session can be removed (409 otherwise).
garmentsRoute.delete('/:id', unavailable('資料庫無法寫入，衣物沒有刪除'), async (c) => {
  await deleteGarment(c.req.param('id'));
  return c.json({ success: true });
});
