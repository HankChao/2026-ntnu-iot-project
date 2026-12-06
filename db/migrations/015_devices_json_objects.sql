-- devices.network / devices.modules were stored as JSON strings ("{\"ip\":…}") because the
-- parameter was cast straight to jsonb (Bun encodes it again). New writes cast through text; this
-- turns the old rows back into JSON objects. Also run on startup (db/schema/clothes.schema.ts).
UPDATE devices SET network = (network #>> '{}')::jsonb WHERE jsonb_typeof(network) = 'string';
UPDATE devices SET modules = (modules #>> '{}')::jsonb WHERE jsonb_typeof(modules) = 'string';
