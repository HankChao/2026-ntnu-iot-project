// MAPS air boxes for the device pages: the list with each box's newest reading, loaded once with one
// request (GET /devices sends `latest` per box), then kept current from /ws:
//   sensor  → the box's newest reading        status → version, uptime, network, modules
//   online  → online / offline                 reconnect → reload the list
// A box that is not in the list yet (first message ever) reloads the list.
// Module-level store; pages call useDevices() from setup.
import { onMounted, onUnmounted, ref } from 'vue';
import { devicesApi, type AirDevice } from '../api/devices.api';
import { connected, onReconnect, subscribe } from '../realtime/wsClient';

export type { AirDevice };

const devices = ref<AirDevice[]>([]);
const loading = ref(true);
const error = ref('');

let loadId = 0;
async function load() {
  const id = ++loadId;
  try {
    const data = await devicesApi.list();
    if (id !== loadId) return;
    devices.value = [...data.devices].sort((a, b) => a.device_id.localeCompare(b.device_id));
    error.value = '';
  } catch {
    if (id === loadId) error.value = '無法讀取空氣盒子清單，請檢查後端。';
  } finally {
    if (id === loadId) loading.value = false;
  }
}

const find = (deviceId: string) => devices.value.find((d) => d.device_id === deviceId);

let users = 0;
let stop: Array<() => void> = [];
function start() {
  stop = [
    subscribe('sensor', (message) => {
      const device = find(message.device_id);
      if (!device) { void load(); return; }
      device.latest = { ...message.sensor, timestamp: message.timestamp };
      device.last_reading = message.timestamp;
    }),
    subscribe('online', (message) => {
      const device = find(message.device_id);
      if (!device) { void load(); return; }
      device.online = message.online;
      device.last_seen = message.timestamp;
    }),
    subscribe('status', (message) => {
      const device = find(message.device_id);
      if (!device) { void load(); return; }
      Object.assign(device, {
        version: message.version ?? device.version, uptime_sec: message.uptime_sec ?? device.uptime_sec,
        network: message.network ?? device.network, modules: message.modules ?? device.modules,
      });
    }),
    onReconnect(() => { void load(); }),
  ];
  void load();
}

export function useDevices() {
  onMounted(() => { if (++users === 1) start(); });
  onUnmounted(() => { if (--users === 0) { stop.forEach((off) => off()); stop = []; } });
  return { devices, loading, error, connected, reload: load };
}
