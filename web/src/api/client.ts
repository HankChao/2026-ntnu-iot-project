// The one way the pages talk to the REST API (/api/v1). Every call:
//   - goes through apiFetch (session cookie, CSRF token on writes, 401 → login page);
//   - gives up after a timeout (default 10 s) with 「伺服器沒有回應」;
//   - can be cancelled with an AbortSignal (the caller then gets the AbortError and should ignore it);
//   - throws ApiError with the server's own message ({ success: false, error }) on 4xx / 5xx.
// Realtime updates do not come from here but from /ws (realtime/wsClient.ts, docs/REALTIME.md).
import { apiFetch } from '../composables/useAuth';

export const API_BASE = '/api/v1';

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export type Query = URLSearchParams | Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;          // JSON, or FormData sent as is
  query?: Query;
  signal?: AbortSignal;    // cancels the request (e.g. a newer query replaced it)
  timeoutMs?: number;
}

export function withQuery(path: string, query?: Query) {
  if (!query) return path;
  const params = query instanceof URLSearchParams ? query : new URLSearchParams(
    Object.entries(query).filter(([, value]) => value !== undefined && value !== null).map(([key, value]) => [key, String(value)]),
  );
  const text = params.toString();
  return text ? `${path}${path.includes('?') ? '&' : '?'}${text}` : path;
}

export const isAbort = (error: unknown) => (error as Error)?.name === 'AbortError';

// The Response itself (after an ok check), for downloads. Same timeout, signal and errors as apiRequest.
export async function apiResponse(path: string, options: RequestOptions = {}): Promise<Response> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => { timedOut = true; controller.abort(); }, options.timeoutMs ?? 10000);
  const forward = () => controller.abort();
  if (options.signal?.aborted) controller.abort();
  options.signal?.addEventListener('abort', forward, { once: true });
  const isForm = options.body instanceof FormData;
  try {
    const response = await apiFetch(withQuery(`${API_BASE}${path}`, options.query), {
      method: options.method ?? 'GET',
      cache: 'no-store',
      signal: controller.signal,
      headers: options.body === undefined || isForm ? undefined : { 'Content-Type': 'application/json' },
      body: options.body === undefined ? undefined : isForm ? options.body as FormData : JSON.stringify(options.body),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new ApiError(data?.error || `伺服器回應 ${response.status}`, response.status);
    }
    return response;
  } catch (error) {
    if (isAbort(error) && timedOut) throw new ApiError('伺服器沒有回應', 0);
    if (error instanceof ApiError || isAbort(error)) throw error;
    throw new ApiError('無法連線到伺服器', 0);
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', forward);
  }
}

// JSON request; resolves with the body when the server answered { success: true, ... }.
export async function apiRequest<T = any>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await apiResponse(path, options);
  const data = await response.json().catch(() => null);
  if (!data || data.success === false) throw new ApiError(data?.error || '伺服器回應格式錯誤', response.status);
  return data as T;
}
