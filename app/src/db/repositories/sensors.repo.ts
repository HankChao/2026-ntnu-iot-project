// MAPS air box readings (sensor_data).
import { dbClient, requireSql } from '../client';
import type { SensorData, SensorPayload } from '../../types';
import { memorySensors } from './memory';

export async function insertSensorData(payload: SensorPayload): Promise<void> {
  if (!dbClient.isConnected()) {
    if (!memorySensors.has(payload.device_id)) {
      memorySensors.set(payload.device_id, []);
    }
    memorySensors.get(payload.device_id)!.push({
      timestamp: payload.timestamp,
      sensor: payload.sensor,
    });
    return;
  }

  const sql = dbClient.sql;
  const s = payload.sensor || {};

  await sql`
    INSERT INTO sensor_data (
      device_id, timestamp, temp, humi, cpu_temp, co2, ave_co2, tvoc, eco2,
      s_h2, s_ethanol, baseline_tvoc, baseline_eco2, illuminance, color_temp,
      ch_r, ch_g, ch_b, ch_c, pm1_ae, pm25_ae, pm10_ae, pm1_sp, pm25_sp, pm10_sp
    ) VALUES (
      ${payload.device_id}, ${payload.timestamp},
      ${s.temp ?? null}, ${s.humi ?? null}, ${s.cpu_temp ?? null},
      ${s.co2 ?? null}, ${s.ave_co2 ?? null}, ${s.tvoc ?? null}, ${s.eco2 ?? null},
      ${s.s_h2 ?? null}, ${s.s_ethanol ?? null}, ${s.baseline_tvoc ?? null}, ${s.baseline_eco2 ?? null},
      ${s.illuminance ?? null}, ${s.color_temp ?? null}, ${s.ch_r ?? null}, ${s.ch_g ?? null},
      ${s.ch_b ?? null}, ${s.ch_c ?? null}, ${s.pm1_ae ?? null}, ${s.pm25_ae ?? null},
      ${s.pm10_ae ?? null}, ${s.pm1_sp ?? null}, ${s.pm25_sp ?? null}, ${s.pm10_sp ?? null}
    )
    ON CONFLICT (device_id, timestamp) DO NOTHING;
  `;
}

export async function batchInsertSensorData(deviceId: string, records: Array<{ timestamp: string; sensor: SensorData }>): Promise<number> {
  if (records.length === 0) return 0;

  if (!dbClient.isConnected()) {
    if (!memorySensors.has(deviceId)) {
      memorySensors.set(deviceId, []);
    }
    const store = memorySensors.get(deviceId)!;
    for (const r of records) {
      store.push(r);
    }
    return records.length;
  }

  const sql = dbClient.sql;

  // Ensure device exists
  await sql`
    INSERT INTO devices (device_id, app, online, last_seen, updated_at)
    VALUES (${deviceId}, 'MAPS6', false, ${records[records.length - 1].timestamp}, NOW())
    ON CONFLICT (device_id) DO NOTHING;
  `;

  let inserted = 0;
  for (const item of records) {
    const s = item.sensor || {};
    await sql`
      INSERT INTO sensor_data (
        device_id, timestamp, temp, humi, cpu_temp, co2, ave_co2, tvoc, eco2,
        s_h2, s_ethanol, baseline_tvoc, baseline_eco2, illuminance, color_temp,
        ch_r, ch_g, ch_b, ch_c, pm1_ae, pm25_ae, pm10_ae, pm1_sp, pm25_sp, pm10_sp
      ) VALUES (
        ${deviceId}, ${item.timestamp},
        ${s.temp ?? null}, ${s.humi ?? null}, ${s.cpu_temp ?? null},
        ${s.co2 ?? null}, ${s.ave_co2 ?? null}, ${s.tvoc ?? null}, ${s.eco2 ?? null},
        ${s.s_h2 ?? null}, ${s.s_ethanol ?? null}, ${s.baseline_tvoc ?? null}, ${s.baseline_eco2 ?? null},
        ${s.illuminance ?? null}, ${s.color_temp ?? null}, ${s.ch_r ?? null}, ${s.ch_g ?? null},
        ${s.ch_b ?? null}, ${s.ch_c ?? null}, ${s.pm1_ae ?? null}, ${s.pm25_ae ?? null},
        ${s.pm10_ae ?? null}, ${s.pm1_sp ?? null}, ${s.pm25_sp ?? null}, ${s.pm10_sp ?? null}
      )
      ON CONFLICT (device_id, timestamp) DO NOTHING;
    `;
    inserted++;
  }

  return inserted;
}

export async function getLatestSensor(deviceId: string): Promise<any | null> {
  if (!dbClient.isConnected()) {
    const list = memorySensors.get(deviceId);
    return list && list.length > 0 ? list[list.length - 1] : null;
  }

  const rows = await dbClient.sql`
    SELECT * FROM sensor_data
    WHERE device_id = ${deviceId}
    ORDER BY timestamp DESC
    LIMIT 1;
  `;
  return rows[0] || null;
}

export async function getSensorHistory(deviceId: string, startDate?: string, endDate?: string, step: number = 1): Promise<any[]> {
  const safeStep = Math.max(1, step);

  if (!dbClient.isConnected()) {
    const list = memorySensors.get(deviceId) || [];
    return safeStep === 1 ? list : list.filter((_, idx) => idx % safeStep === 0);
  }

  const sql = dbClient.sql;
  const startTs = startDate ? (startDate.length === 10 ? `${startDate} 00:00:00` : startDate) : null;
  const endTs = endDate ? (endDate.length === 10 ? `${endDate} 23:59:59.999` : endDate) : null;

  if (safeStep === 1) {
    if (startTs && endTs) {
      return await sql`
        SELECT * FROM sensor_data
        WHERE device_id = ${deviceId}
          AND timestamp >= ${startTs}::timestamptz
          AND timestamp <= ${endTs}::timestamptz
        ORDER BY timestamp ASC;
      `;
    }
    return await sql`
      SELECT * FROM sensor_data
      WHERE device_id = ${deviceId}
      ORDER BY timestamp ASC;
    `;
  }

  // Stepped query
  if (startTs && endTs) {
    return await sql`
      WITH ranked AS (
        SELECT *, ROW_NUMBER() OVER (ORDER BY timestamp ASC) AS rnum
        FROM sensor_data
        WHERE device_id = ${deviceId}
          AND timestamp >= ${startTs}::timestamptz
          AND timestamp <= ${endTs}::timestamptz
      )
      SELECT * FROM ranked
      WHERE (rnum - 1) % ${safeStep} = 0
      ORDER BY timestamp ASC;
    `;
  }

  return await sql`
    WITH ranked AS (
      SELECT *, ROW_NUMBER() OVER (ORDER BY timestamp ASC) AS rnum
      FROM sensor_data
      WHERE device_id = ${deviceId}
    )
    SELECT * FROM ranked
    WHERE (rnum - 1) % ${safeStep} = 0
    ORDER BY timestamp ASC;
  `;
}

export async function getDeviceDates(deviceId: string): Promise<string[]> {
  if (!dbClient.isConnected()) {
    const list = memorySensors.get(deviceId) || [];
    const dates = new Set(list.map(item => item.timestamp.slice(0, 10)));
    return Array.from(dates).sort();
  }

  const rows = await dbClient.sql`
    SELECT DISTINCT TO_CHAR(timestamp, 'YYYY-MM-DD') AS date
    FROM sensor_data
    WHERE device_id = ${deviceId}
    ORDER BY date ASC;
  `;
  return rows.map((r: any) => r.date);
}

export interface DateSummary {
  date: string;
  count: number;
  min_time: string;
  max_time: string;
}

export async function getDeviceDateSummary(deviceId: string): Promise<DateSummary[]> {
  if (!dbClient.isConnected()) {
    const list = memorySensors.get(deviceId) || [];
    const dateMap = new Map<string, { count: number; min_time: string; max_time: string }>();
    for (const item of list) {
      const d = item.timestamp.slice(0, 10);
      const curr = dateMap.get(d) || { count: 0, min_time: item.timestamp, max_time: item.timestamp };
      curr.count++;
      if (item.timestamp < curr.min_time) curr.min_time = item.timestamp;
      if (item.timestamp > curr.max_time) curr.max_time = item.timestamp;
      dateMap.set(d, curr);
    }
    return Array.from(dateMap.entries())
      .map(([date, val]) => ({ date, ...val }))
      .sort((a, b) => a.date.localeCompare(b.date));
  }

  const rows = await dbClient.sql`
    SELECT
      TO_CHAR(timestamp AT TIME ZONE 'Asia/Taipei', 'YYYY-MM-DD') AS date,
      COUNT(*)::int AS count,
      MIN(timestamp) AS min_time,
      MAX(timestamp) AS max_time
    FROM sensor_data
    WHERE device_id = ${deviceId}
    GROUP BY 1
    ORDER BY date ASC;
  `;
  return rows.map((r: any) => ({
    date: r.date,
    count: r.count,
    min_time: r.min_time,
    max_time: r.max_time,
  }));
}

// ===== Temperature / humidity next to the clip readings (no in-memory stand-in) =====
export type AirReading = { timestamp: Date | string; temp: number | null; humi: number | null };

export async function airReadings(deviceId: string, start: Date, end: Date): Promise<AirReading[]> {
  return requireSql('clothes')`
    SELECT timestamp, temp, humi FROM sensor_data
    WHERE device_id = ${deviceId} AND timestamp >= ${start} AND timestamp <= ${end}
    ORDER BY timestamp LIMIT 20000`;
}

export async function latestAir(deviceId: string): Promise<AirReading | null> {
  const rows = await requireSql('clothes')`
    SELECT timestamp, temp, humi FROM sensor_data WHERE device_id = ${deviceId}
    ORDER BY timestamp DESC LIMIT 1`;
  return rows[0] ?? null;
}

// The air box that reported most recently (the last fallback when pairing a clip with an air box).
export async function lastReportingDevice(): Promise<string | null> {
  const rows = await requireSql('clothes')`SELECT device_id FROM sensor_data ORDER BY timestamp DESC LIMIT 1`;
  return rows[0]?.device_id ?? null;
}
