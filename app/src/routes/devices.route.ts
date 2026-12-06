// /api/v1/devices: MAPS air boxes — list, name, remote configuration, commands, readings and backfill.
import { Hono } from 'hono';
import { HttpError, isUniqueViolation } from '../lib/errors';
import { unavailable, type AppEnv } from '../middleware/error';
import { deviceAuth } from '../middleware/auth';
import {
  deviceNameTaken, getDevice, getDeviceConfig, getDevices, setDeviceConfig, updateDeviceName,
} from '../db/repositories/devices.repo';
import {
  batchInsertSensorData, getDeviceDateSummary, getDeviceDates, getLatestSensor, getSensorHistory,
} from '../db/repositories/sensors.repo';
import { mqttPublisher } from '../services/mqtt/publisher';
import { parseBackfillCsv } from '../services/devices/backfill';
import type { CommandPayload, SensorData } from '../types';

export const devicesRoute = new Hono<AppEnv>();

// Every air box, each with its newest reading (`latest`) and its time (`last_reading`), so the
// device list needs no request per box.
devicesRoute.get('/', async (c) => {
  const devices = await getDevices();
  return c.json({ success: true, count: devices.length, devices });
});

devicesRoute.get('/:id', async (c) => {
  const id = c.req.param('id');
  const device = await getDevice(id);
  if (!device) {
    return c.json({ success: false, error: 'Device not found' }, 404);
  }
  const config = await getDeviceConfig(id);
  return c.json({ success: true, device, config });
});

// Air box names: 1–40 characters after trimming, stored trimmed. undefined = bad value.
export function parseDisplayName(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined;
  const name = value.trim();
  return name.length >= 1 && name.length <= 40 ? name : undefined;
}

// Only the display name. Names must not repeat between air boxes.
devicesRoute.patch('/:id', unavailable('資料庫無法寫入，名稱沒有儲存'), async (c) => {
  const id = c.req.param('id');
  const body = await c.req.json().catch(() => ({}));
  if (body.display_name !== undefined) {
    const name = parseDisplayName(body.display_name);
    if (name === undefined) throw new HttpError(400, '名稱必須是 1～40 個字');
    const taken = new HttpError(409, `已經有名為「${name}」的空氣盒子`);
    try {
      if (!await getDevice(id)) throw new HttpError(404, '找不到這個空氣盒子');
      if (await deviceNameTaken(id, name)) throw taken;
      await updateDeviceName(id, name);
    } catch (error) {
      // The unique index catches a name taken at the same moment.
      throw isUniqueViolation(error) ? taken : error;
    }
  }
  const device = await getDevice(id);
  return c.json({ success: true, device });
});

devicesRoute.get('/:id/config', async (c) => {
  const config = await getDeviceConfig(c.req.param('id'));
  return c.json({ success: true, config });
});

devicesRoute.patch('/:id/config', async (c) => {
  const id = c.req.param('id');
  const body = await c.req.json().catch(() => ({}));
  const updated = await setDeviceConfig(id, body);

  // Sync to box via MQTT set_config command
  await mqttPublisher.sendCommand(id, {
    action: 'set_config',
    timestamp: new Date().toISOString(),
    params: { config: updated },
  });

  return c.json({ success: true, config: updated });
});

// ===== Commands (remote box instructions) =====
devicesRoute.post('/:id/command', async (c) => {
  const id = c.req.param('id');
  const body = await c.req.json<CommandPayload>().catch(() => null);

  if (!body || !body.action) {
    return c.json({ success: false, error: 'Invalid command payload: missing action' }, 400);
  }

  const command: CommandPayload = {
    action: body.action,
    timestamp: body.timestamp || new Date().toISOString(),
    params: body.params || {},
  };

  const published = await mqttPublisher.sendCommand(id, command);

  return c.json({
    success: true,
    device_id: id,
    action: command.action,
    published,
    timestamp: command.timestamp,
  });
});

// ===== Readings =====
devicesRoute.get('/:id/sensor/latest', async (c) => {
  const id = c.req.param('id');
  const latest = await getLatestSensor(id);
  if (!latest) {
    return c.json({ success: false, error: 'No sensor data found' }, 404);
  }
  return c.json({ success: true, device_id: id, data: latest });
});

devicesRoute.get('/:id/sensor/history', async (c) => {
  const id = c.req.param('id');
  const start = c.req.query('start');
  const end = c.req.query('end');
  const step = parseInt(c.req.query('step') || '1', 10);

  const history = await getSensorHistory(id, start, end, step);

  return c.json({
    success: true,
    device_id: id,
    start,
    end,
    step,
    count: history.length,
    records: history,
  });
});

devicesRoute.get('/:id/dates', async (c) => {
  const id = c.req.param('id');
  const dates = await getDeviceDates(id);
  return c.json({ success: true, device_id: id, dates });
});

// ===== Backfill from the box itself (session, or HTTP Basic with the MQTT credentials) =====
// Stored record counts and time range per day, so the box knows what to send.
devicesRoute.get('/:id/date-summary', deviceAuth, async (c) => {
  const deviceId = c.req.param('id');
  const summaries = await getDeviceDateSummary(deviceId);
  return c.json({
    success: true,
    device_id: deviceId,
    summaries,
  });
});

// JSON batch: { records: [{ timestamp, sensor }] }
devicesRoute.post('/:id/backfill', deviceAuth, async (c) => {
  const deviceId = c.req.param('id');
  const body = await c.req.json().catch(() => null);

  if (!body || !Array.isArray(body.records)) {
    return c.json({ success: false, error: 'Expected { records: [...] }' }, 400);
  }

  const validRecords: Array<{ timestamp: string; sensor: SensorData }> = [];
  for (const item of body.records) {
    if (item && item.timestamp && item.sensor) {
      validRecords.push({
        timestamp: item.timestamp,
        sensor: item.sensor,
      });
    }
  }

  const inserted = await batchInsertSensorData(deviceId, validRecords);

  return c.json({
    success: true,
    device_id: deviceId,
    date: body.date,
    total: body.records.length,
    inserted,
  });
});

// Multipart CSV upload (the box's SD card log).
devicesRoute.post('/:id/backfill/csv', deviceAuth, async (c) => {
  const deviceId = c.req.param('id');
  const body = (await c.req.parseBody().catch(() => ({}))) as Record<string, string | File>;
  const file = body['file'];

  if (!file || typeof file === 'string') {
    return c.json({ success: false, error: 'No CSV file uploaded' }, 400);
  }

  try {
    const parsed = parseBackfillCsv(await (file as Blob).text());
    if (!parsed) {
      return c.json({ success: false, error: 'CSV file is empty or missing data rows' }, 400);
    }
    const inserted = await batchInsertSensorData(deviceId, parsed.records);
    return c.json({
      success: true,
      device_id: deviceId,
      total_rows: parsed.totalRows,
      inserted,
    });
  } catch (err) {
    return c.json({ success: false, error: `Failed to parse CSV: ${(err as Error).message}` }, 500);
  }
});
