// Live drying predictions: what the pages show about them, and the predictor's own endpoints.
//
// The predictor service (iot_server/predictor) writes predictions into the database; the server
// adds `live` to every drying session: the predictor's newest prediction while it is fresh,
// otherwise the starting estimate (source 'baseline', the garment's average drying time).
// The pages never depend on the predictor: with it stopped or switched off everything falls back
// to the starting estimate. Method names come from the predictor ('ekf', 'rf', or one added later).
import { apiFetch } from './useAuth';
import type { Garment, Live, Session } from './useDrying';
import { dryAtOf } from './useDrying';

const MIN = 60000;
const API = '/api/v1/clothes';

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
  dryTime: number;            // expected dry time (ms)
  moist: number | null;       // remaining moisture % (100 − progress); null when there is none
  estimated: boolean;         // moist is a time share, not measured (random forest)
  done: boolean;              // measured progress says dry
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
  const done = measured && progress != null && progress >= 0.95 && dryTime <= now;
  return {
    dryTime, moist, estimated: moist != null && !measured, done, overdue: !done && dryTime <= now,
    collecting: source === 'baseline' && predictionEnabled && now - session.startedAt < COLLECTING_MIN * MIN,
    source, sourceText: sourceLabel(source),
  };
}

async function get(path: string) {
  const response = await apiFetch(`${API}${path}`, { cache: 'no-store' });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data?.success) throw new Error(data?.error || `HTTP ${response.status}`);
  return data;
}

export interface PredictionPoint { at: number; method: string; shown: boolean; scenario: string | null; etaAt: number; progress: number | null; modelVersion: string | null }
// Hours from started_at: the filtered weight so far, and the predicted weight from now on.
export interface PredictionCurve { at: number; method: string; pastT: number[]; pastW: number[]; futureT: number[]; futureW: number[] }
export interface SessionPrediction { history: PredictionPoint[]; curve: PredictionCurve | null }

/* eslint-disable @typescript-eslint/no-explicit-any */
export async function fetchSessionPrediction(sessionId: string): Promise<SessionPrediction> {
  const data = await get(`/sessions/${encodeURIComponent(sessionId)}/prediction`);
  const c = data.curve;
  return {
    history: data.history.map((p: any) => ({
      at: new Date(p.created_at).getTime(), method: p.method, shown: p.shown, scenario: p.scenario,
      etaAt: new Date(p.eta_at).getTime(), progress: p.progress, modelVersion: p.model_version,
    })),
    curve: c ? { at: new Date(c.created_at).getTime(), method: c.method, pastT: c.past_t_h ?? [], pastW: c.past_w ?? [], futureT: c.future_t_h ?? [], futureW: c.future_w ?? [] } : null,
  };
}

export interface PredictorStatus {
  enabled: boolean; online: boolean; updatedAt: number | null;
  chain: string[]; shadow: string[]; errors: Record<string, string>; version: string | null;
  models: { method: string; version: string; trainedAt: number; nSessions: number; cvMaeH: number | null }[];
}
export async function fetchPredictorStatus(): Promise<PredictorStatus> {
  const data = (await get('/prediction/status')).status;
  const info = data.info ?? {};
  return {
    enabled: data.enabled, online: data.online, updatedAt: data.updated_at ? new Date(data.updated_at).getTime() : null,
    chain: info.chain ?? [], shadow: info.shadow ?? [], errors: info.errors ?? {}, version: info.version ?? null,
    models: (data.models ?? []).map((m: any) => ({
      method: m.method, version: m.version, trainedAt: new Date(m.trained_at).getTime(), nSessions: m.n_sessions, cvMaeH: m.cv_mae_h,
    })),
  };
}
/* eslint-enable @typescript-eslint/no-explicit-any */
