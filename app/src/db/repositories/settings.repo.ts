// app_settings rows (key → JSON). The whitelist and defaults are in services/settings.service.ts.
import { requireSql } from '../client';

export async function settingRows(): Promise<Array<{ key: string; value: string }>> {
  return requireSql('settings')`SELECT key, value::text AS value FROM app_settings`;
}

export async function saveSettings(values: Record<string, unknown>): Promise<void> {
  await requireSql('settings').begin(async (tx: any) => {
    for (const [key, value] of Object.entries(values)) {
      // Bound as text and cast in SQL: a parameter typed jsonb would be encoded again as a JSON string.
      await tx`
        INSERT INTO app_settings (key, value, updated_at) VALUES (${key}, ${JSON.stringify(value)}::text::jsonb, now())
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()`;
    }
  });
}
