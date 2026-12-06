// In-memory stand-in used by the MAPS air box repositories (devices.repo.ts, sensors.repo.ts) when
// PostgreSQL is not connected. Inherited from MAPS-server so its unit tests run without a database.
// The clip, drying, firmware, weather and settings repositories never use it: they answer 503.
import type { Device, DeviceConfig, SensorData } from '../../types';

export const memoryDevices = new Map<string, Device>();
export const memoryConfigs = new Map<string, DeviceConfig>();
export const memorySensors = new Map<string, Array<{ timestamp: string; sensor: SensorData }>>();
