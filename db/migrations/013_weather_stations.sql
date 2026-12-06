-- Applied automatically by app/src/db/schema/weather.schema.ts (ensureWeatherSchema) at startup.
-- The one fixed CWA station of the whole site, chosen on the web page. Changing it adds a row with
-- `since` = the time of the change; older observations, CSV columns and charts keep the station of their time.
-- A database that already stored observations starts with that station (the earliest one stored).
CREATE TABLE IF NOT EXISTS weather_stations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    station_id TEXT NOT NULL,
    station_name TEXT NOT NULL,
    county TEXT,
    town TEXT,
    since TIMESTAMPTZ NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
