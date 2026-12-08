// /api/v1/clothes/notices: what the dryness detection tells the user (shown on the overview).
import { Hono } from 'hono';
import { unavailable, type AppEnv } from '../middleware/error';
import { getNotices, readAllNotices, readNotice } from '../services/clothes/notices.service';

export const noticesRoute = new Hono<AppEnv>();

// Newest first, at most 50; ?unread=1 for the unread ones only.
noticesRoute.get('/', unavailable('資料庫無法讀取，通知暫時不可用'), async (c) =>
  c.json({ success: true, notices: await getNotices(c.req.query('unread') === '1') }));

noticesRoute.post('/read-all', unavailable('資料庫無法寫入，通知沒有標成已讀'), async (c) =>
  c.json({ success: true, count: await readAllNotices() }));

noticesRoute.post('/:id/read', unavailable('資料庫無法寫入，通知沒有標成已讀'), async (c) => {
  await readNotice(c.req.param('id'));
  return c.json({ success: true });
});
