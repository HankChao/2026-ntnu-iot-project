// /api/v1/settings: site-wide settings (currently the demo data switch).
import { Hono } from 'hono';
import { jsonBody } from '../lib/validation';
import { unavailable, type AppEnv } from '../middleware/error';
import { getSettings, parseSettingsPatch, updateSettings } from '../services/settings.service';

export const settingsRoute = new Hono<AppEnv>();

settingsRoute.get('/', unavailable('資料庫無法讀取，設定暫時不可用'), async (c) =>
  c.json({ success: true, settings: await getSettings() }));

settingsRoute.patch('/', unavailable('資料庫無法寫入，設定沒有儲存'), async (c) => {
  const patch = parseSettingsPatch(await jsonBody(c));
  return c.json({ success: true, settings: await updateSettings(patch) });
});
