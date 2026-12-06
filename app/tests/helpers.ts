import { Hono } from 'hono';
import { errorHandler, type AppEnv } from '../src/middleware/error';

// A route mounted the way the app mounts it: errors go through the global handler (HttpError → 4xx, else 503).
export function mount(prefix: string, route: Hono<any>) {
  return new Hono<AppEnv>().onError(errorHandler).route(prefix, route);
}
