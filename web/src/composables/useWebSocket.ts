// Component helper over the page's single /ws connection (realtime/wsClient.ts): every message goes
// to onMessage while the component is mounted. Pages that need one message type use
// wsClient.subscribe directly.
import { onMounted, onUnmounted } from 'vue';
import { connected, subscribe, type RealtimeMessage } from '../realtime/wsClient';

export type TelemetryMessage = RealtimeMessage;

export function useWebSocket(onMessage?: (data: TelemetryMessage) => void) {
  let stop: (() => void) | undefined;
  onMounted(() => { stop = subscribe('*', (message) => onMessage?.(message)); });
  onUnmounted(() => stop?.());
  return { isConnected: connected };
}
