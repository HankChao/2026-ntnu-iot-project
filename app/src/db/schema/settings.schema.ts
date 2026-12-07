// app_settings: site-wide settings shared by every browser, key → JSON value (whitelist in settings.service.ts).
import { dbClient, schemaReady } from '../client';
import { DbUnavailableError } from '../../lib/errors';

export async function ensureSettingsSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new DbUnavailableError();
  await dbClient.sql`
    CREATE TABLE IF NOT EXISTS app_settings (
      key TEXT PRIMARY KEY,
      value JSONB NOT NULL,
      updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  schemaReady.settings = true;
}
