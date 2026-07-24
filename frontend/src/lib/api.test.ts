import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAuthStore } from '@/store/useAuthStore';

import { apiFetch, ApiError } from './api';

const originalLocation = window.location;

function stubLocation(pathname: string) {
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { ...originalLocation, pathname, href: pathname },
  });
}

function stub401(message = 'Token has expired.') {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      json: async () => ({ message }),
    }),
  );
}

describe('apiFetch — 401 handling', () => {
  beforeEach(() => {
    useAuthStore.setState({
      session: { token: 'stale-token', user: { id: 'u1', email: 'a@b.com', name: 'A', avatarUrl: null } },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, 'location', { configurable: true, value: originalLocation });
    vi.unstubAllGlobals();
  });

  it('clears the stale session and redirects to /auth?expired=1', async () => {
    stubLocation('/read/abc/1');
    stub401();

    await expect(apiFetch('/manga/abc/chapter/1')).rejects.toThrow(ApiError);

    expect(useAuthStore.getState().session).toBeNull();
    expect(window.location.href).toBe('/auth?expired=1');
  });

  it('does not loop-redirect when already on /auth', async () => {
    stubLocation('/auth');
    stub401();

    await expect(apiFetch('/reading-status')).rejects.toThrow(ApiError);

    expect(useAuthStore.getState().session).toBeNull();
    expect(window.location.href).toBe('/auth');
  });

  it('still throws the backend message as ApiError.message', async () => {
    stubLocation('/read/abc/1');
    stub401('Token has expired.');

    await expect(apiFetch('/manga/abc/chapter/1')).rejects.toMatchObject({
      message: 'Token has expired.',
      status: 401,
    });
  });
});
