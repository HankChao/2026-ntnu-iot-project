// /api/v1/clothes/prediction: the predictor service as the website sees it (it writes the tables,
// the app reads them; see services/clothes/livePrediction.ts).
import { Hono } from 'hono';
import { unavailable, type AppEnv } from '../middleware/error';
import { predictorStatus, requestRetrain } from '../services/clothes/livePrediction';

export const predictionRoute = new Hono<AppEnv>();

predictionRoute.get('/status', unavailable('資料庫無法讀取，預測服務狀態暫時不可用'), async (c) =>
  c.json({ success: true, status: await predictorStatus() }));

// Retrain the random forest on the predictor's next run; it is only switched to if cross-validation
// is not worse (same rule as the automatic retraining).
predictionRoute.post('/retrain', unavailable('資料庫無法寫入，重新訓練沒有排入'), async (c) => {
  const { request, created } = await requestRetrain();
  return c.json({ success: true, request, created }, created ? 201 : 200);
});
