// Global error handling (Hono app.onError).
//   HttpError           → its own status (400 / 404 / 409) and message
//   anything else       → 503: the database (or MQTT) is not usable. The message is the one the route
//                         declared with unavailable(...), so the page can say what did not happen.
// Routes therefore just throw; they never catch to fake a success.
import type { Context, ErrorHandler, MiddlewareHandler } from 'hono';
import { createMiddleware } from 'hono/factory';
import { HTTPException } from 'hono/http-exception';
import { HttpError } from '../lib/errors';

export type AppEnv = { Variables: { unavailable?: string } };

const DEFAULT_UNAVAILABLE = '資料庫無法使用，請檢查後端與 PostgreSQL';

// Declares the 503 message of the route it is placed in front of.
export const unavailable = (message: string): MiddlewareHandler<AppEnv> =>
  createMiddleware<AppEnv>(async (c, next) => {
    c.set('unavailable', message);
    await next();
  });

export const errorHandler: ErrorHandler<AppEnv> = (error, c: Context<AppEnv>) => {
  if (error instanceof HttpError) return c.json({ success: false, error: error.message }, error.status);
  if (error instanceof HTTPException) return error.getResponse();
  const message = c.get('unavailable') ?? DEFAULT_UNAVAILABLE;
  // Unexpected errors are logged; a plain "not connected" is expected while PostgreSQL is down.
  if (!/unavailable/i.test(error.message)) console.error(`[API] ${c.req.method} ${c.req.path}:`, error);
  return c.json({ success: false, error: message }, 503);
};
