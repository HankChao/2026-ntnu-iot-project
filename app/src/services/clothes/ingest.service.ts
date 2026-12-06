// A clip reading arriving on MQTT → clothes_raw. The time is the arrival time on the server.
import { parseClothesRaw } from './validation';
import { clipIdForDevice, defaultClipId } from '../../db/repositories/clips.repo';
import { insertClothesRaw } from '../../db/repositories/clothes-raw.repo';

// Shown on GET /clothes/latest as ingestion_error.
export const ingestState = { lastError: null as string | null };

let pending = 0;
// deviceId: the id in the clip's topic; null for the shared topic of firmware before 0.5.0.
export async function ingestClothesRaw(message: string, receivedAt: Date, retained = false, deviceId: string | null = null): Promise<void> {
  // A retained message may be old; arrival time must not make it appear newly measured.
  if (retained) throw new Error('Retained clothes telemetry is not accepted');
  const raw = parseClothesRaw(message);
  if (pending >= 16) throw new Error('Clothes ingestion busy; record dropped');
  pending++;
  try {
    const clipId = deviceId ? await clipIdForDevice(deviceId) : await defaultClipId();
    if (!clipId) throw new Error('No clip to store the reading for');
    await insertClothesRaw(raw, receivedAt, clipId);
    ingestState.lastError = null;
  } catch (error) {
    ingestState.lastError = 'Database write failed';
    throw error;
  } finally {
    pending--;
  }
}
