// clothes_raw: one row per clip reading (the time is added by the server when the MQTT message arrives).
// clothes_raw.clip_id and its index are added by drying.schema.ts once the clips table exists.
import { dbClient, schemaReady, type Sql } from '../client';
import { DbUnavailableError } from '../../lib/errors';

// Idempotent migration runs for both new and existing database volumes.
export async function ensureClothesSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new DbUnavailableError();
  const sql = dbClient.sql;
  await sql`
    CREATE TABLE IF NOT EXISTS clothes_raw (
      id BIGSERIAL PRIMARY KEY,
      timestamp TIMESTAMPTZ NOT NULL,
      hx711_raw INTEGER CHECK (hx711_raw BETWEEN -8388608 AND 8388607),
      ads1115_raw INTEGER CHECK (ads1115_raw BETWEEN -32768 AND 32767),
      touch_raw INTEGER CHECK (touch_raw BETWEEN 0 AND 4194303)
    )`;
  await sql`CREATE INDEX IF NOT EXISTS clothes_raw_timestamp_idx ON clothes_raw (timestamp DESC, id DESC)`;
  await ensureAirboxNameIndex(sql);
  await repairDeviceJson(sql);
  schemaReady.clothes = true;
}

// devices.network / devices.modules were written double-encoded (a JSON string holding the JSON) until
// the write cast through text; turn such rows back into objects. Finds nothing once repaired.
async function repairDeviceJson(sql: Sql) {
  for (const column of ['network', 'modules']) {
    await sql.unsafe(`UPDATE devices SET ${column} = (${column} #>> '{}')::jsonb WHERE jsonb_typeof(${column}) = 'string'`);
  }
}

// Air box names must not repeat (ignoring case and surrounding spaces). If an old database already
// has a repeat the index cannot be built; renaming still checks in code, so only warn.
async function ensureAirboxNameIndex(sql: Sql) {
  try {
    await sql`CREATE UNIQUE INDEX IF NOT EXISTS devices_display_name_key ON devices (lower(btrim(display_name))) WHERE display_name IS NOT NULL`;
  } catch (error) {
    console.warn('[Clothes] Air box names repeat, unique index not created:', (error as Error).message);
  }
}
