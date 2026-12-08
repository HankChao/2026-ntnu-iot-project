// Live drying predictions: what the pages show about them, and the predictor's own endpoints.
//
// The predictor service (iot_server/predictor) writes predictions into the database; the server
// adds `live` to every drying session: the predictor's newest prediction while it is fresh,
// otherwise the starting estimate (source 'baseline', the garment's average drying time).
// The pages never depend on the predictor: with it stopped or switched off everything falls back
// to the starting estimate. Method names come from the predictor ('ekf', 'rf', or one added later).
import { ref } from 'vue';
import { predictionApi } from '../api/prediction.api';
import { onReconnect, subscribe } from '../realtime/wsClient';
import type { Garment, Live, Session } from './useDrying';
import { dryAtOf } from './useDrying';

const MIN = 60000;

// The predictor needs about ten minutes of readings (and a run) before its first prediction.
export const COLLECTING_MIN = 12;
// Methods whose progress comes from the measured weight (so "dry" can be trusted). The random
// forest's progress is only the elapsed share of its predicted time.
const MEASURED = new Set(['ekf']);

export function sourceLabel(source: string | null | undefined): string {
  if (!source || source === 'baseline') return '起始估計';
  if (source === 'ekf') return 'EKF 即時';
  if (source === 'rf') return '估算';
  return source;
}

// How the predictor will treat a garment (the same rule as predictor/src/predictor/profile.py).
export type GarmentMode = 'history' | 'dry_weight' | 'estimate';
export function garmentMode(g: Pick<Garment, 'validRecords' | 'dryWeightG'> | null | undefined): GarmentMode {
  if (g && g.validRecords > 0) return 'history';
  if (g && g.dryWeightG != null) return 'dry_weight';
  return 'estimate';
}
export const MODE_TEXT: Record<GarmentMode, { badge: string; detail: string }> = {
  history: { badge: '精準', detail: '有過去的紀錄，晾衣時用重量即時預測（EKF）' },
  dry_weight: { badge: '精準', detail: '量過乾重，晾衣時用重量即時預測（EKF）' },
  estimate: { badge: '估算', detail: '新衣物、沒量乾重：用其他衣物學到的模型估算，先量乾重會更準' },
};

export interface LiveView {
  dryTime: number | null;     // expected dry time (ms); null: no estimate (no garment picked yet)
  moist: number | null;       // remaining moisture % (100 − progress); null when there is none
  estimated: boolean;         // moist is a time share, not measured (random forest)
  done: boolean;              // measured progress says dry, or the dryness detection saw stage 2
  almost: boolean;            // the dryness detection saw stage 1 ("almost dry") but not stage 2 yet
  overdue: boolean;           // past the expected time without a measured "dry"
  collecting: boolean;        // started a moment ago, the live prediction is not there yet
  source: string;
  sourceText: string;
}

// What the overview shows for a real session. Demo sessions keep their simulated curves.
export function liveView(session: Session, now: number, predictionEnabled: boolean): LiveView {
  const live: Live | null = session.live;
  const source = live?.source ?? 'baseline';
  const dryTime = live?.etaAt || dryAtOf(session);
  const progress = source !== 'baseline' ? live?.progress ?? null : null;
  const moist = progress == null ? null : Math.max(0, Math.min(100, Math.round((1 - progress) * 100)));
  const measured = MEASURED.has(source);
  // The dryness detection (docs/DRY-DETECTION.md) is measured too: stage 2 is "dry through".
  const done = session.stage2At !== null || (measured && progress != null && progress >= 0.95 && dryTime !== null && dryTime <= now);
  return {
    dryTime, moist, estimated: moist != null && !measured, done, almost: !done && session.stage1At !== null,
    overdue: !done && session.stage1At === null && dryTime !== null && dryTime <= now,
    collecting: source === 'baseline' && predictionEnabled && now - session.startedAt < COLLECTING_MIN * MIN,
    // Once the dryness detection has a stage, that is what the tile shows.
    source, sourceText: session.stage1At !== null ? '自動判斷' : sourceLabel(source),
  };
}

export interface PredictionPoint { at: number; method: string; shown: boolean; scenario: string | null; etaAt: number; progress: number | null; modelVersion: string | null }
// Hours from started_at: the filtered weight so far, and the predicted weight from now on.
export interface PredictionCurve { at: number; method: string; pastT: number[]; pastW: number[]; futureT: number[]; futureW: number[] }
export interface SessionPrediction { history: PredictionPoint[]; curve: PredictionCurve | null }

/* eslint-disable @typescript-eslint/no-explicit-any */
export async function fetchSessionPrediction(sessionId: string): Promise<SessionPrediction> {
  const data = await predictionApi.session(sessionId);
  const c = data.curve;
  return {
    history: data.history.map((p: any) => ({
      at: new Date(p.created_at).getTime(), method: p.method, shown: p.shown, scenario: p.scenario,
      etaAt: new Date(p.eta_at).getTime(), progress: p.progress, modelVersion: p.model_version,
    })),
    curve: c ? { at: new Date(c.created_at).getTime(), method: c.method, pastT: c.past_t_h ?? [], pastW: c.past_w ?? [], futureT: c.future_t_h ?? [], futureW: c.future_w ?? [] } : null,
  };
}

export interface PredictorError { step: string; message: string; firstAt: number; lastAt: number; count: number }
export interface PredictorRequest { id: number; requestedAt: number; startedAt: number | null; doneAt: number | null; result: Record<string, unknown> | null }
export interface PredictorStatus {
  enabled: boolean; online: boolean; updatedAt: number | null;
  chain: string[]; shadow: string[]; errors: Record<string, string>; version: string | null; cycleMs: number | null;
  models: { method: string; version: string; trainedAt: number; nSessions: number; cvMaeH: number | null }[];
  // Next automatic retrains as the predictor sees them (its last run).
  schedule: { dailyHour: number | null; delayMin: number | null; newRecordsAt: number | null; nextDailyAt: number | null } | null;
  lastTrain: { at: number; reason: string; version: string; cvMaeH: number | null; nSessions: number; promoted: boolean } | null;
  recentErrors: PredictorError[];   // newest first, one entry per distinct error
  requests: PredictorRequest[];     // retrain requests from the site, newest first
}
const time = (value: unknown) => (value ? new Date(value as string).getTime() : null);
export async function fetchPredictorStatus(): Promise<PredictorStatus> {
  const data = (await predictionApi.status()).status;
  const info = data.info ?? {};
  const sc = info.schedule, lt = info.last_train;
  return {
    enabled: data.enabled, online: data.online, updatedAt: time(data.updated_at),
    chain: info.chain ?? [], shadow: info.shadow ?? [], errors: info.errors ?? {}, version: info.version ?? null, cycleMs: info.cycle_ms ?? null,
    models: (data.models ?? []).map((m: any) => ({
      method: m.method, version: m.version, trainedAt: new Date(m.trained_at).getTime(), nSessions: m.n_sessions, cvMaeH: m.cv_mae_h,
    })),
    schedule: sc ? { dailyHour: sc.daily_hour ?? null, delayMin: sc.delay_min ?? null, newRecordsAt: time(sc.new_records_at), nextDailyAt: time(sc.next_daily_at) } : null,
    lastTrain: lt ? { at: time(lt.at)!, reason: lt.reason, version: lt.version, cvMaeH: lt.cv_mae_h ?? null, nSessions: lt.n_sessions, promoted: !!lt.promoted } : null,
    recentErrors: (info.recent_errors ?? []).map((e: any) => ({ step: e.step, message: e.message, firstAt: time(e.first_at)!, lastAt: time(e.last_at)!, count: e.count ?? 1 })),
    requests: (data.requests ?? []).map((r: any) => ({ id: r.id, requestedAt: time(r.requested_at)!, startedAt: time(r.started_at), doneAt: time(r.done_at), result: r.result ?? null })),
  };
}

// Queues a retrain for the predictor's next run; a request still waiting is reused.
export async function requestRetrain(): Promise<void> {
  await predictionApi.retrain();
}

// ---------------------------------------------------------------- predictor status (shared)
// One copy for every component that shows it (clip detail, settings). Loaded when the first one
// mounts; after that only /ws `prediction_changed` (status: true, sent about once a minute while the
// predictor runs, and when it goes offline) and reconnecting reload it. Nothing is polled.
const predictorStatus = ref<PredictorStatus | null>(null);
const predictorStatusError = ref('');
const statusCheckedAt = ref(Date.now());
let statusUsers = 0;
let statusStops: Array<() => void> = [];
let statusRequest = 0;

export async function loadPredictorStatus() {
  const request = ++statusRequest;
  try {
    const status = await fetchPredictorStatus();
    if (request !== statusRequest) return;
    predictorStatus.value = status;
    predictorStatusError.value = '';
  } catch (err) {
    if (request === statusRequest) predictorStatusError.value = `無法讀取預測服務狀態：${(err as Error).message}`;
  } finally {
    if (request === statusRequest) statusCheckedAt.value = Date.now();
  }
}

// Call from setup(); stop() from onUnmounted.
export function usePredictorStatus() {
  if (statusUsers++ === 0) {
    void loadPredictorStatus();
    statusStops = [
      subscribe('prediction_changed', (message) => { if (message.status) void loadPredictorStatus(); }),
      onReconnect(() => { void loadPredictorStatus(); }),
    ];
  }
  let stopped = false;
  const stop = () => {
    if (stopped) return;
    stopped = true;
    if (--statusUsers === 0) { statusStops.forEach((s) => s()); statusStops = []; }
  };
  return { status: predictorStatus, error: predictorStatusError, checkedAt: statusCheckedAt, reload: loadPredictorStatus, stop };
}

export const TRAIN_REASON: Record<string, string> = { manual: '手動', daily: '每日', new_records: '新紀錄', no_model: '第一次' };
export const STEP_TEXT: Record<string, string> = { label: '標註紀錄', request: '手動訓練', train: '自動訓練', predict: '預測', ekf: 'EKF', rf: '隨機森林' };
/* eslint-enable @typescript-eslint/no-explicit-any */
