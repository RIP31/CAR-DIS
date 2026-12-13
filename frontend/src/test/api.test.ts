import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import type { AxiosError, InternalAxiosRequestConfig } from 'axios';
import api, { attachCsrfToken, getErrorMessage, handleResponseError, setUnauthorizedHandler } from '../services/api';

const config = (method: string, url = '/api/purchases') =>
  ({ method, url, headers: {} as Record<string, string> }) as unknown as InternalAxiosRequestConfig;

const clearCookies = () => {
  document.cookie.split('; ').forEach((c) => {
    const name = c.split('=')[0];
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
};

describe('API client', () => {
  beforeEach(() => {
    localStorage.clear();
    clearCookies();
  });
  afterEach(() => setUnauthorizedHandler(null));

  it('sends cookies with every request and never uses localStorage tokens', () => {
    localStorage.setItem('token', 'legacy_token');
    const result = attachCsrfToken(config('get'));
    expect(api.defaults.withCredentials).toBe(true);
    expect((result.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it('adds the CSRF header from the cookie on state-changing requests', () => {
    document.cookie = 'cardis_csrf=csrf-value-123; path=/';
    for (const method of ['post', 'put', 'patch', 'delete']) {
      const result = attachCsrfToken(config(method));
      expect((result.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-value-123');
    }
  });

  it('does not add the CSRF header on safe requests', () => {
    document.cookie = 'cardis_csrf=csrf-value-123; path=/';
    const result = attachCsrfToken(config('get'));
    expect((result.headers as Record<string, string>)['X-CSRF-Token']).toBeUndefined();
  });

  it('notifies the auth layer on 401 from protected endpoints', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    const error = { response: { status: 401 }, config: { url: '/api/purchases/my-purchases' } } as AxiosError;
    await expect(handleResponseError(error)).rejects.toBe(error);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it('ignores 401 from login and the session probe', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    for (const url of ['/api/auth/login', '/api/auth/me']) {
      const error = { response: { status: 401 }, config: { url } } as AxiosError;
      await expect(handleResponseError(error)).rejects.toBe(error);
    }
    expect(handler).not.toHaveBeenCalled();
  });

  it('extracts readable error messages', () => {
    expect(getErrorMessage({ response: { status: 409, data: { detail: 'Vehicle out of stock' } } }, 'x')).toBe('Vehicle out of stock');
    expect(getErrorMessage({ response: { status: 429, data: {} } }, 'x')).toMatch(/Too many attempts/);
    expect(getErrorMessage({ message: 'Network Error' }, 'x')).toMatch(/Network error/);
    expect(getErrorMessage({ response: { status: 500, data: { detail: ['bad'] } } }, 'fallback')).toBe('fallback');
  });
});
