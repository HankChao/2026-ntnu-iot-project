// Over-the-air firmware: uploaded images, one job per clip and rollout, and what each clip reports it runs.
import { dbClient, schemaReady } from '../client';
import { DbUnavailableError } from '../../lib/errors';

// Needs the clips table (drying.schema.ts) first.
export async function ensureFirmwareSchema(): Promise<void> {
  if (!dbClient.isConnected()) throw new DbUnavailableError();
  const sql = dbClient.sql;
  await sql`
    CREATE TABLE IF NOT EXISTS firmware_images (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      filename TEXT NOT NULL,
      version TEXT NOT NULL,
      project TEXT NOT NULL,
      built TEXT NOT NULL,
      elf_sha TEXT NOT NULL UNIQUE CHECK (elf_sha ~ '^[0-9a-f]{64}$'),
      size INTEGER NOT NULL CHECK (size > 0),
      token TEXT NOT NULL,
      data BYTEA NOT NULL,
      uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  await sql`
    CREATE TABLE IF NOT EXISTS firmware_jobs (
      id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      clip_id UUID NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
      image_id UUID NOT NULL REFERENCES firmware_images(id) ON DELETE CASCADE,
      state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'downloading', 'done', 'failed', 'cancelled')),
      progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
      detail TEXT,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )`;
  // A clip has at most one update under way.
  await sql`CREATE UNIQUE INDEX IF NOT EXISTS firmware_jobs_one_active ON firmware_jobs (clip_id) WHERE state IN ('queued', 'downloading')`;
  // What each clip last said it is running.
  await sql`
    CREATE TABLE IF NOT EXISTS clip_firmware (
      clip_id UUID PRIMARY KEY REFERENCES clips(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      elf_sha TEXT NOT NULL,
      reported_at TIMESTAMPTZ NOT NULL
    )`;
  schemaReady.firmware = true;
}
