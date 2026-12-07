// The predictor service writes to PostgreSQL directly, so the app cannot announce its writes the way
// it announces its own (events.ts). Every WATCH_INTERVAL_MS the app reads a short signature of the
// predictor's tables and emits `prediction_changed` when it differs, so pages reload over /ws instead
// of polling: `sessions` when the live predictions shown on active sessions may have changed (a new
// prediction, one going stale, the switch in the settings), `status` when the predictor's heartbeat,
// online state or a retrain request changed. A failed read is skipped; nothing is emitted for it.
import { globalEventBus, type EventBus } from '../../lib/event-bus';
import { predictionSignature } from '../../db/repositories/prediction.repo';
import { LIVE_MAX_AGE_MS, PREDICTOR_STALE_MS } from './livePrediction';

export const WATCH_INTERVAL_MS = 20_000;

const ms = (value: Date | null) => (value ? new Date(value).getTime() : null);

// Pure: the two parts of the signature that the pages care about.
export function signatureParts(row: Awaited<ReturnType<typeof predictionSignature>>, now: number) {
  const status = ms(row.status_updated);
  return {
    sessions: JSON.stringify([ms(row.last_prediction), row.fresh_sessions, row.enabled]),
    status: JSON.stringify([status, status !== null && now - status <= PREDICTOR_STALE_MS, ms(row.last_request), row.enabled]),
  };
}

export function createPredictionWatch(read = () => predictionSignature(LIVE_MAX_AGE_MS), bus: EventBus = globalEventBus) {
  let last: { sessions: string; status: string } | null = null;
  return async function check(now = Date.now()) {
    let parts;
    try {
      parts = signatureParts(await read(), now);
    } catch {
      return;  // no database or tables yet: try again next time
    }
    // The first read only sets the baseline: pages load the current state themselves.
    if (last) {
      const sessions = parts.sessions !== last.sessions;
      const status = parts.status !== last.status;
      if (sessions || status) bus.emit('prediction_changed', { sessions, status, timestamp: new Date(now).toISOString() });
    }
    last = parts;
  };
}

export function startPredictionWatch(): () => void {
  const check = createPredictionWatch();
  void check();
  const timer = setInterval(() => void check(), WATCH_INTERVAL_MS);
  return () => clearInterval(timer);
}
