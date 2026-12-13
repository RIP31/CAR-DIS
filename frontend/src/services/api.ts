import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';

/**
 * API client.
 *
 * Authentication uses the HttpOnly `cardis_session` cookie set by the backend,
 * so the access token is never stored in (or readable from) JavaScript.
 * State-changing requests echo the `cardis_csrf` cookie in the `X-CSRF-Token`
 * header (double-submit CSRF protection).
 */
export const CSRF_COOKIE = 'cardis_csrf';
export const CSRF_HEADER = 'X-CSRF-Token';
const SAFE_METHODS = new Set(['get', 'head', 'options']);

// Paths whose 401 is an expected answer, not an expired session.
const AUTH_PATHS = ['/api/auth/login', '/api/auth/me', '/api/auth/register', '/api/auth/logout', '/api/auth/password', '/api/auth/verify'];

const api = axios.create({
  baseURL: '',
  withCredentials: true,
  timeout: 20000,
});

export const readCookie = (name: string): string | null => {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.split('; ').find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
};

export const attachCsrfToken = (config: InternalAxiosRequestConfig): InternalAxiosRequestConfig => {
  const method = (config.method || 'get').toLowerCase();
  if (!SAFE_METHODS.has(method)) {
    const token = readCookie(CSRF_COOKIE);
    if (token && config.headers) {
      config.headers[CSRF_HEADER] = token;
    }
  }
  return config;
};

api.interceptors.request.use(attachCsrfToken, (error) => Promise.reject(error));

type UnauthorizedHandler = () => void;
let unauthorizedHandler: UnauthorizedHandler | null = null;

/** Registered by AuthProvider: called when an authenticated request gets 401. */
export const setUnauthorizedHandler = (handler: UnauthorizedHandler | null) => {
  unauthorizedHandler = handler;
};

export const handleResponseError = (error: AxiosError) => {
  const status = error.response?.status;
  const url = error.config?.url || '';
  if (status === 401 && !AUTH_PATHS.some((path) => url.startsWith(path)) && unauthorizedHandler) {
    unauthorizedHandler();
  }
  return Promise.reject(error);
};

api.interceptors.response.use((response) => response, handleResponseError);

/** Human-readable message from an API error (backend errors are `{detail, code}`). */
export const getErrorMessage = (error: unknown, fallback: string): string => {
  const err = error as AxiosError<{ detail?: unknown }>;
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (err?.response?.status === 429) return 'Too many attempts. Please wait a moment and try again.';
  if (err?.code === 'ECONNABORTED') return 'The request timed out. Please try again.';
  if (err && !err.response && err.message) return 'Network error. Please check your connection.';
  return fallback;
};

export default api;
