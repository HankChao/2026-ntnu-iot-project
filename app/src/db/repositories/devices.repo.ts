// MAPS air boxes: the devices table, their remote configuration (device_configs) and system stats.
import { dbClient, requireSql } from '../client';
import type { Device, DeviceConfig, StatusPayload } from '../../types';
import { memoryConfigs, memoryDevices, memorySensors } from './memory';

export async function upsertDeviceStatus(status: StatusPayload): Promise<void> {
  if (!dbClient.isConnected()) {
    const existing = memoryDevices.get(status.device_id) || {
      device_id: status.device_id,
      display_name: status.device_id,
      app: status.app || 'MAPS6',
      online: true,
    };
    memoryDevices.set(status.device_id, {
      ...existing,
      version: status.version,
      uptime_sec: status.uptime_sec,
      network: status.network,
      mcu_firmware: status.mcu_firmware,
      modules: status.modules,
      last_seen: status.timestamp,
      updated_at: new Date().toISOString(),
    });
    return;
  }

  const sql = dbClient.sql;
  // Bound as text and cast in SQL: a parameter typed jsonb would be encoded again as a JSON string.
  const networkJson = JSON.stringify(status.network || {});
  const modulesJson = JSON.stringify(status.modules || {});
  const mcuFw = status.mcu_firmware || null;
  const uptime = status.uptime_sec || 0;

  await sql`
    INSERT INTO devices (device_id, app, version, mcu_firmware, online, last_seen, network, modules, uptime_sec, updated_at)
    VALUES (${status.device_id}, ${status.app || 'MAPS6'}, ${status.version}, ${mcuFw}, true, ${status.timestamp}, ${networkJson}::text::jsonb, ${modulesJson}::text::jsonb, ${uptime}, NOW())
    ON CONFLICT (device_id) DO UPDATE SET
      version = EXCLUDED.version,
      mcu_firmware = EXCLUDED.mcu_firmware,
      online = true,
      last_seen = EXCLUDED.last_seen,
      network = EXCLUDED.network,
      modules = EXCLUDED.modules,
      uptime_sec = EXCLUDED.uptime_sec,
      updated_at = NOW();
  `;

  // Auto ensure default device_configs
  await sql`
    INSERT INTO device_configs (device_id) VALUES (${status.device_id}) ON CONFLICT (device_id) DO NOTHING;
  `;
}

export async function setDeviceOnline(deviceId: string, online: boolean, timestamp: string): Promise<void> {
  if (!dbClient.isConnected()) {
    const dev = memoryDevices.get(deviceId);
    if (dev) {
      dev.online = online;
      dev.last_seen = timestamp;
      dev.updated_at = new Date().toISOString();
    } else {
      memoryDevices.set(deviceId, {
        device_id: deviceId,
        display_name: deviceId,
        app: 'MAPS6',
        online,
        last_seen: timestamp,
      });
    }
    return;
  }

  await dbClient.sql`
    INSERT INTO devices (device_id, online, last_seen, updated_at)
    VALUES (${deviceId}, ${online}, ${timestamp}, NOW())
    ON CONFLICT (device_id) DO UPDATE SET
      online = EXCLUDED.online,
      last_seen = EXCLUDED.last_seen,
      updated_at = NOW();
  `;
}

export type DeviceWithLatest = Device & { last_reading: Date | string | null; latest: Record<string, unknown> | null };

// Every air box with its newest sensor row (`latest`, the same row as GET /devices/:id/sensor/latest)
// and its time (`last_reading`). Two queries in total: the LATERAL join finds each box's newest row
// through the (device_id, timestamp) index, then those rows are read at once — no query per box.
export async function getDevices(): Promise<DeviceWithLatest[]> {
  if (!dbClient.isConnected()) {
    return Array.from(memoryDevices.values()).map((device) => {
      const list = memorySensors.get(device.device_id);
      const last = list?.length ? list[list.length - 1] : null;
      return { ...device, last_reading: last?.timestamp ?? null, latest: last ? { timestamp: last.timestamp, ...last.sensor } : null };
    });
  }

  const sql = dbClient.sql;
  const devices = await sql`
    SELECT d.*, l.id AS latest_id
    FROM devices d
    LEFT JOIN LATERAL (
      SELECT s.id FROM sensor_data s WHERE s.device_id = d.device_id ORDER BY s.timestamp DESC LIMIT 1
    ) l ON true
    ORDER BY d.device_id ASC`;
  const ids = devices.map((device: { latest_id: string | null }) => device.latest_id).filter((id: unknown) => id != null);
  const rows = ids.length ? await sql`SELECT * FROM sensor_data WHERE id IN ${sql(ids)}` : [];
  const byId = new Map<string, any>(rows.map((row: any) => [String(row.id), row]));
  return devices.map(({ latest_id: latestId, ...device }: any) => {
    const latest = latestId == null ? null : byId.get(String(latestId)) ?? null;
    return { ...device, last_reading: latest?.timestamp ?? null, latest };
  });
}

export async function getDevice(deviceId: string): Promise<Device | null> {
  if (!dbClient.isConnected()) {
    return memoryDevices.get(deviceId) || null;
  }

  const rows = await dbClient.sql`SELECT * FROM devices WHERE device_id = ${deviceId}`;
  return rows[0] || null;
}

// Another air box already using this name (case and surrounding spaces ignored)?
export async function deviceNameTaken(deviceId: string, displayName: string): Promise<boolean> {
  if (!dbClient.isConnected()) {
    const name = displayName.trim().toLowerCase();
    return [...memoryDevices.values()].some((d: any) => d.device_id !== deviceId && (d.display_name ?? '').trim().toLowerCase() === name);
  }
  const rows = await dbClient.sql`
    SELECT 1 FROM devices WHERE lower(btrim(display_name)) = lower(btrim(${displayName})) AND device_id <> ${deviceId}`;
  return rows.length > 0;
}

export async function updateDeviceName(deviceId: string, displayName: string): Promise<boolean> {
  if (!dbClient.isConnected()) {
    const dev = memoryDevices.get(deviceId);
    if (dev) {
      dev.display_name = displayName;
      return true;
    }
    return false;
  }

  await dbClient.sql`
    UPDATE devices SET display_name = ${displayName}, updated_at = NOW() WHERE device_id = ${deviceId}
  `;
  return true;
}

export async function getDeviceConfig(deviceId: string): Promise<DeviceConfig> {
  const defaultConfig: DeviceConfig = {
    device_id: deviceId,
    sensor_interval: 60,
    status_interval: 300,
    lass_upload: true,
    mqtt_upload: true,
  };

  if (!dbClient.isConnected()) {
    return memoryConfigs.get(deviceId) || defaultConfig;
  }

  const rows = await dbClient.sql`SELECT * FROM device_configs WHERE device_id = ${deviceId}`;
  return rows[0] || defaultConfig;
}

export async function setDeviceConfig(deviceId: string, config: Partial<DeviceConfig>): Promise<DeviceConfig> {
  const current = await getDeviceConfig(deviceId);
  const updated: DeviceConfig = {
    ...current,
    ...config,
    device_id: deviceId,
    updated_at: new Date().toISOString(),
  };

  if (!dbClient.isConnected()) {
    memoryConfigs.set(deviceId, updated);
    return updated;
  }

  const rows = await dbClient.sql`
    INSERT INTO device_configs (device_id, sensor_interval, status_interval, lass_upload, mqtt_upload, updated_at)
    VALUES (${deviceId}, ${updated.sensor_interval}, ${updated.status_interval}, ${updated.lass_upload}, ${updated.mqtt_upload}, NOW())
    ON CONFLICT (device_id) DO UPDATE SET
      sensor_interval = EXCLUDED.sensor_interval,
      status_interval = EXCLUDED.status_interval,
      lass_upload = EXCLUDED.lass_upload,
      mqtt_upload = EXCLUDED.mqtt_upload,
      updated_at = NOW()
    RETURNING *;
  `;
  return rows[0];
}

export async function getSystemStats(): Promise<any> {
  if (!dbClient.isConnected()) {
    return {
      total_devices: memoryDevices.size,
      online_devices: Array.from(memoryDevices.values()).filter(d => d.online).length,
      total_records: Array.from(memorySensors.values()).reduce((sum, list) => sum + list.length, 0),
      database_connected: false,
    };
  }

  const sql = dbClient.sql;
  const [devStats] = await sql`
    SELECT
      COUNT(*)::int AS total_devices,
      COUNT(*) FILTER (WHERE online = true)::int AS online_devices
    FROM devices;
  `;

  const [sensorStats] = await sql`
    SELECT
      COUNT(*)::int AS total_records,
      MIN(timestamp) AS oldest_record,
      MAX(timestamp) AS newest_record
    FROM sensor_data;
  `;

  return {
    total_devices: devStats?.total_devices ?? 0,
    online_devices: devStats?.online_devices ?? 0,
    total_records: sensorStats?.total_records ?? 0,
    oldest_record: sensorStats?.oldest_record ?? null,
    newest_record: sensorStats?.newest_record ?? null,
    database_connected: true,
  };
}

// ===== For the clip pages (no in-memory stand-in: without the database these answer 503) =====
export type AirboxRow = { device_id: string; display_name: string | null; online: boolean; last_reading: Date | null };

// Every air box that has reported, newest reading first, for the dashboard picker. The LATERAL join
// reads one row per box through the (device_id, timestamp) index instead of max() over its readings.
export async function listAirboxes(): Promise<AirboxRow[]> {
  return requireSql('clothes')`
    SELECT d.device_id, d.display_name, d.online, l.timestamp AS last_reading
    FROM devices d
    LEFT JOIN LATERAL (
      SELECT s.timestamp FROM sensor_data s WHERE s.device_id = d.device_id ORDER BY s.timestamp DESC LIMIT 1
    ) l ON true
    ORDER BY last_reading DESC NULLS LAST, d.device_id`;
}

export async function deviceExists(tx: any, deviceId: string): Promise<boolean> {
  return (await tx`SELECT 1 FROM devices WHERE device_id = ${deviceId}`).length > 0;
}
