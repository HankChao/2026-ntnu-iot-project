// /api/v1/clothes/sessions: drying sessions and records; /api/v1/clothes/demo/reset.
import { Hono } from 'hono';
import { includeDemo, jsonBody } from '../lib/validation';
import { unavailable, type AppEnv } from '../middleware/error';
import {
  deleteRecord, endSession, getSession, listActiveSessions, listRecords, startSession, swapGarment, updateRecord,
} from '../services/clothes/drying.service';
import { parseGarmentId, parseOutcome, parseRecordPatch, parseRecordsQuery, parseStart } from '../services/clothes/drying.validation';
import { resetDemoData } from '../services/clothes/demo.service';
import { predictionHistory } from '../services/clothes/livePrediction';

export const sessionsRoute = new Hono<AppEnv>();

sessionsRoute.get('/active', unavailable('資料庫無法讀取，晾衣中清單暫時不可用'), async (c) =>
  c.json({ success: true, sessions: await listActiveSessions(includeDemo(c)) }));

sessionsRoute.post('/', unavailable('資料庫無法寫入，晾衣沒有開始'), async (c) => {
  const body = parseStart(await jsonBody(c));
  return c.json({ success: true, session: await startSession(body, new Date()) }, 201);
});

sessionsRoute.patch('/:id/garment', unavailable('資料庫無法寫入，衣物沒有更換'), async (c) => {
  const garmentId = parseGarmentId(await jsonBody(c));
  return c.json({ success: true, session: await swapGarment(c.req.param('id'), garmentId, new Date()) });
});

sessionsRoute.post('/:id/end', unavailable('資料庫無法寫入，晾衣沒有結束'), async (c) => {
  const outcome = parseOutcome(await jsonBody(c));
  return c.json({ success: true, session: await endSession(c.req.param('id'), outcome, new Date()) });
});

// Ended sessions (records). start/end are optional and filter on started_at.
sessionsRoute.get('/', unavailable('資料庫無法讀取，晾衣紀錄暫時不可用'), async (c) => {
  const { start, end, limit } = parseRecordsQuery(c.req.query());
  return c.json({ success: true, ...(await listRecords(start, end, limit, includeDemo(c))) });
});

// One session, drying or ended. Registered after /active so that path keeps its meaning.
sessionsRoute.get('/:id', unavailable('資料庫無法讀取，晾衣紀錄暫時不可用'), async (c) =>
  c.json({ success: true, session: await getSession(c.req.param('id')) }));

// Every prediction the predictor wrote for this session (shown and shadow), and the newest curve.
sessionsRoute.get('/:id/prediction', unavailable('資料庫無法讀取，預測紀錄暫時不可用'), async (c) => {
  const session = await getSession(c.req.param('id'));
  return c.json({ success: true, live: session.live, started_at: session.started_at, ...(await predictionHistory(session.id)) });
});

// Ended records only: move to another garment and/or correct the times.
sessionsRoute.patch('/:id', unavailable('資料庫無法寫入，晾衣紀錄沒有更新'), async (c) => {
  const patch = parseRecordPatch(await jsonBody(c));
  return c.json({ success: true, session: await updateRecord(c.req.param('id'), patch, new Date()) });
});

sessionsRoute.delete('/:id', unavailable('資料庫無法寫入，晾衣紀錄沒有刪除'), async (c) => {
  await deleteRecord(c.req.param('id'));
  return c.json({ success: true });
});

// ===== Demo data (/clothes/demo) =====
export const demoRoute = new Hono<AppEnv>();

// Deletes every demo row and writes a fresh set relative to now; real data is not touched.
demoRoute.post('/reset', unavailable('資料庫無法寫入，示範資料沒有重設'), async (c) => {
  await resetDemoData();
  return c.json({ success: true });
});
