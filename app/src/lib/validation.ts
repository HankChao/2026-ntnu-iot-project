// Small input helpers shared by routes and services. Pure except jsonBody, which reads the request.
import type { Context } from 'hono';
import { HttpError } from './errors';

// Clips, garments, sessions, firmware images and jobs use server-generated UUIDs.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (value: unknown): value is string => typeof value === 'string' && UUID.test(value);

export const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

export function checkKeys(body: Record<string, unknown>, allowed: string[]) {
  const extra = Object.keys(body).filter((key) => !allowed.includes(key));
  if (extra.length) throw new HttpError(400, `不支援的欄位：${extra.join(', ')}`);
}

// The request body as JSON; a body that does not parse is the caller's mistake (400).
export async function jsonBody(c: Context, message = '內容必須是 JSON'): Promise<unknown> {
  try { return await c.req.json(); } catch { throw new HttpError(400, message); }
}

// An optional time from a query string: undefined → fallback, unparsable → NaN date (caller decides).
export function parseTime(text: string | undefined, fallback: Date): Date;
export function parseTime(text: string | undefined, fallback: null): Date | null;
export function parseTime(text: string | undefined, fallback: Date | null): Date | null {
  return text === undefined ? fallback : new Date(text);
}
export const validDate = (date: Date | null): date is Date => date !== null && Number.isFinite(date.getTime());

// [start, end] from ?start=&end=. Defaults apply to missing values; null when a value does not parse,
// start comes after end (or equals it, with strict), or the range is longer than maxMs.
export function parseTimeRange(
  query: { start?: string; end?: string }, defaults: { start: Date; end: Date }, maxMs: number, strict = false,
): { start: Date; end: Date } | null {
  const start = parseTime(query.start, defaults.start);
  const end = parseTime(query.end, defaults.end);
  if (!validDate(start) || !validDate(end)) return null;
  if (strict ? start >= end : start > end) return null;
  if (end.getTime() - start.getTime() > maxMs) return null;
  return { start, end };
}

// ?demo=include adds demo rows; without it lists hold real data only. undefined = bad value.
export function parseDemoQuery(value: string | undefined): boolean | undefined {
  if (value === undefined) return false;
  return value === 'include' ? true : undefined;
}

export function includeDemo(c: Context) {
  const include = parseDemoQuery(c.req.query('demo'));
  if (include === undefined) throw new HttpError(400, 'demo 參數只接受 include');
  return include;
}
