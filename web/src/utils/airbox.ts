// Small display helpers for the MAPS air box pages.

export function formatUptime(sec?: number): string {
  if (!sec) return '-';
  const days = Math.floor(sec / 86400);
  const hours = Math.floor((sec % 86400) / 3600);
  const mins = Math.floor((sec % 3600) / 60);
  if (days > 0) return `${days}天 ${hours}時 ${mins}分`;
  return `${hours} 小時 ${mins} 分鐘`;
}

export function formatTimestamp(ts?: string | null): string {
  if (!ts) return '-';
  const d = new Date(ts);
  if (isNaN(d.getTime())) return ts;
  return d.toLocaleString('zh-TW', { hour12: false });
}

// devices.network / devices.modules are JSON. Rows written before the JSONB fix hold the JSON text
// as a JSON string ("{\"ip\":…}"), so parse that too.
export function jsonField<T = Record<string, unknown>>(value: unknown): T | null {
  if (typeof value === 'string') {
    try { return JSON.parse(value) as T; } catch { return null; }
  }
  return value && typeof value === 'object' ? value as T : null;
}

// Today in the browser's time zone as YYYY-MM-DD (the history page works in whole days).
export function dateString(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
