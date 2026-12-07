-- Applied automatically (idempotently) by app/src/db/schema/weather.schema.ts at startup.
-- Also usable manually when upgrading an existing PostgreSQL volume.
-- CWA observations of the fixed station (weather_stations, set on the web page), stored every 5 minutes
-- by app/src/services/weather/poller.ts, plus hourly CODiS rows imported with app/scripts/import-codis.ts.
-- observed_at is CWA's observation time; rain_day_mm is the total since 00:00 Taipei time.
-- Only what matters for drying is kept: no wind direction, pressure, gust, UV, 10-minute rain or raw JSON.
CREATE TABLE IF NOT EXISTS weather_obs (
    id BIGSERIAL PRIMARY KEY,
    dataset TEXT NOT NULL,                 -- O-A0001-001 / O-A0002-001 / O-A0003-001 / CODiS
    station_id TEXT NOT NULL,
    station_name TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    temp DOUBLE PRECISION,                 -- °C
    hum DOUBLE PRECISION,                  -- %RH
    wind_speed DOUBLE PRECISION,           -- m/s, 10-minute average
    rain_1h_mm DOUBLE PRECISION,           -- O-A0002, and the hour's rain in CODiS
    rain_day_mm DOUBLE PRECISION,          -- since 00:00 today
    sunshine_h DOUBLE PRECISION,           -- O-A0003 SunshineDuration: hours of sunshine so far today
    sunshine_1h_h DOUBLE PRECISION,        -- CODiS: sunshine within the hour
    radiation_1h_mj DOUBLE PRECISION,      -- CODiS: global radiation within the hour, MJ/m²
    weather TEXT,                          -- O-A0003 weather text, e.g. 晴, 晴有靄
    UNIQUE (dataset, station_id, observed_at)
);
ALTER TABLE weather_obs DROP COLUMN IF EXISTS wind_dir;
ALTER TABLE weather_obs DROP COLUMN IF EXISTS gust;
ALTER TABLE weather_obs DROP COLUMN IF EXISTS pressure;
ALTER TABLE weather_obs DROP COLUMN IF EXISTS rain_10min_mm;
ALTER TABLE weather_obs DROP COLUMN IF EXISTS uv;
ALTER TABLE weather_obs DROP COLUMN IF EXISTS raw;
CREATE INDEX IF NOT EXISTS weather_obs_station_time_idx ON weather_obs (station_id, observed_at);
