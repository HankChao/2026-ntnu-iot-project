// weather_obs: stored CWA observations (for training / CSV and charts). observed_at is CWA's
// observation time; fetched_at is when the server got it. Only the fields drying needs are stored.
// weather_stations: the one fixed station for the whole site; changing it adds a row (since = then).
import { dbClient, schemaReady } from '../client';
import { DbUnavailableError } from '../../lib/errors';

export async function ensureWeatherSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new DbUnavailableError();
  const sql = dbClient.sql;
  await sql`
    CREATE TABLE IF NOT EXISTS weather_obs (
      id BIGSERIAL PRIMARY KEY,
      dataset TEXT NOT NULL,
      station_id TEXT NOT NULL,
      station_name TEXT NOT NULL,
      observed_at TIMESTAMPTZ NOT NULL,
      fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      temp DOUBLE PRECISION,
      hum DOUBLE PRECISION,
      wind_speed DOUBLE PRECISION,
      rain_1h_mm DOUBLE PRECISION,
      rain_day_mm DOUBLE PRECISION,
      sunshine_h DOUBLE PRECISION,
      sunshine_1h_h DOUBLE PRECISION,
      radiation_1h_mj DOUBLE PRECISION,
      weather TEXT,
      UNIQUE (dataset, station_id, observed_at)
    )`;
  // Columns of the first version that are no longer stored.
  for (const column of ['wind_dir', 'gust', 'pressure', 'rain_10min_mm', 'uv', 'raw']) {
    await sql.unsafe(`ALTER TABLE weather_obs DROP COLUMN IF EXISTS ${column}`);
  }
  await sql`CREATE INDEX IF NOT EXISTS weather_obs_station_time_idx ON weather_obs (station_id, observed_at)`;
  await sql`
    CREATE TABLE IF NOT EXISTS weather_stations (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      station_id TEXT NOT NULL,
      station_name TEXT NOT NULL,
      county TEXT,
      town TEXT,
      since TIMESTAMPTZ NOT NULL UNIQUE,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  // A database that stored observations before the station became a setting keeps using that station.
  const [{ count }] = await sql`SELECT count(*)::int AS count FROM weather_stations`;
  if (count === 0) {
    const first = await sql`
      SELECT station_id, station_name, observed_at FROM weather_obs WHERE dataset <> 'O-A0002-001'
      ORDER BY observed_at LIMIT 1`;
    if (first.length) {
      await sql`
        INSERT INTO weather_stations (station_id, station_name, since)
        VALUES (${first[0].station_id}, ${first[0].station_name}, ${first[0].observed_at}) ON CONFLICT DO NOTHING`;
    }
  }
  schemaReady.weather = true;
}
