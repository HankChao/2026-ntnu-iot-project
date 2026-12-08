// The one /ws connection of the whole page (see docs/REALTIME.md).
//
//   subscribe(type, handler)  handler for one message type ('*' = every message); returns unsubscribe
//   onReconnect(handler)      called each time the connection is back after it dropped, so a page can
//                             reload over REST what it missed (events are not replayed)
//   connected                 reactive: the socket is open
//
// The socket opens with the first subscriber and closes a little after the last one leaves (so a
// route change does not drop and reopen it). It reconnects with backoff 1 s → 2 s → 4 s … 30 s.
import { ref } from 'vue';

export type RealtimeMessage = { type: string; [key: string]: any };
type Handler = (message: RealtimeMessage) => void;

// ===== Message types sent by the server =====
export type ClothesRawMessage = {
  type: 'clothes_raw'; clip_id: string; id: string; timestamp: string;
  hx711_raw: number | null; ads1115_raw: number | null; touch_raw: number | null;
};
export type SensorMessage = { type: 'sensor'; device_id: string; timestamp: string; sensor: Record<string, number | null | undefined> };
export type StatusMessage = {
  type: 'status'; device_id: string; version?: string; uptime_sec?: number;
  network?: Record<string, unknown>; modules?: Record<string, boolean>;
};
export type OnlineMessage = { type: 'online'; device_id: string; online: boolean; timestamp: string };
export type CommandAckMessage = { type: 'command_ack'; device_id: string; action: string; success: boolean; timestamp: string };
export type FirmwareUpdateMessage = { type: 'firmware_update'; reason: 'report' | 'rollout' | 'cancel' | 'upload'; clip_id: string | null; timestamp: string };
export type DryingChangedMessage = {
  type: 'drying_changed'; entity: 'clip' | 'garment' | 'session' | 'demo' | 'notice'; action: 'create' | 'update' | 'delete';
  id: string | null; timestamp: string;
};
// The predictor service wrote something (docs/REALTIME.md): sessions = reload active sessions, status = reload its status.
export type PredictionChangedMessage = { type: 'prediction_changed'; sessions: boolean; status: boolean; timestamp: string };
export interface MessageMap {
  clothes_raw: ClothesRawMessage;
  sensor: SensorMessage;
  status: StatusMessage;
  online: OnlineMessage;
  command_ack: CommandAckMessage;
  firmware_update: FirmwareUpdateMessage;
  drying_changed: DryingChangedMessage;
  prediction_changed: PredictionChangedMessage;
  '*': RealtimeMessage;
}

const BACKOFF_MIN_MS = 1000;
const BACKOFF_MAX_MS = 30000;
const IDLE_CLOSE_MS = 10000;

const handlers = new Map<string, Set<Handler>>();
const reconnectHandlers = new Set<() => void>();
export const connected = ref(false);

let socket: WebSocket | null = null;
let backoff = BACKOFF_MIN_MS;
let retryTimer: ReturnType<typeof setTimeout> | undefined;
let idleTimer: ReturnType<typeof setTimeout> | undefined;
let wasOpen = false;  // has been open before: the next open is a reconnect
let users = 0;

function url() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws`;
}

function dispatch(message: RealtimeMessage) {
  for (const key of [message.type, '*']) {
    handlers.get(key)?.forEach((handler) => {
      try { handler(message); } catch (error) { console.error(`[wsClient] handler for ${key} failed`, error); }
    });
  }
}

function connect() {
  clearTimeout(retryTimer);
  if (socket || !users) return;
  let ws: WebSocket;
  try { ws = new WebSocket(url()); } catch { scheduleRetry(); return; }
  socket = ws;
  ws.onopen = () => {
    connected.value = true;
    backoff = BACKOFF_MIN_MS;
    if (wasOpen) reconnectHandlers.forEach((handler) => {
      try { handler(); } catch (error) { console.error('[wsClient] reconnect handler failed', error); }
    });
    wasOpen = true;
  };
  ws.onmessage = (event) => {
    let message: RealtimeMessage;
    try { message = JSON.parse(event.data); } catch { return; }
    if (message && typeof message.type === 'string') dispatch(message);
  };
  ws.onclose = () => {
    if (socket !== ws) return;
    socket = null;
    connected.value = false;
    scheduleRetry();
  };
  ws.onerror = () => ws.close();  // onclose schedules the retry
}

function scheduleRetry() {
  if (!users) return;
  clearTimeout(retryTimer);
  retryTimer = setTimeout(connect, backoff);
  backoff = Math.min(backoff * 2, BACKOFF_MAX_MS);
}

function addUser() {
  users++;
  clearTimeout(idleTimer);
  connect();
}

function removeUser() {
  users = Math.max(0, users - 1);
  if (users) return;
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    if (users) return;
    clearTimeout(retryTimer);
    const ws = socket;
    socket = null; connected.value = false; wasOpen = false; backoff = BACKOFF_MIN_MS;
    ws?.close();
  }, IDLE_CLOSE_MS);
}

export function subscribe<K extends keyof MessageMap>(type: K, handler: (message: MessageMap[K]) => void): () => void {
  let set = handlers.get(type);
  if (!set) handlers.set(type, set = new Set());
  set.add(handler as Handler);
  addUser();
  let active = true;
  return () => {
    if (!active) return;
    active = false;
    set!.delete(handler as Handler);
    removeUser();
  };
}

export function onReconnect(handler: () => void): () => void {
  reconnectHandlers.add(handler);
  addUser();
  let active = true;
  return () => {
    if (!active) return;
    active = false;
    reconnectHandlers.delete(handler);
    removeUser();
  };
}

export const wsClient = { subscribe, onReconnect, connected };
