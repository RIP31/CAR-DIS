/**
 * Minimal client-side logger.
 *
 * Axios errors carry the full request (headers, body with personal data, CSRF
 * token). Only a short, sanitized summary is ever logged, and only in
 * development builds.
 */
interface ErrorLike {
  message?: unknown;
  code?: unknown;
  response?: { status?: unknown };
}

export const summarizeError = (error: unknown): string => {
  const err = (error ?? {}) as ErrorLike;
  const status = typeof err.response?.status === 'number' ? ` (HTTP ${err.response.status})` : '';
  const code = typeof err.code === 'string' ? ` [${err.code}]` : '';
  const message = typeof err.message === 'string' ? err.message.slice(0, 200) : 'Unknown error';
  return `${message}${status}${code}`;
};

export const logError = (context: string, error?: unknown): void => {
  if (!import.meta.env.DEV || import.meta.env.MODE === 'test') return;
  console.warn(`[car-dis] ${context}: ${summarizeError(error)}`);
};
