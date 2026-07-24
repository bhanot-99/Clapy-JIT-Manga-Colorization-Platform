import { renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useAuthStore } from '@/store/useAuthStore';

import { useAuthenticatedImage } from './useAuthenticatedImage';

function fakeBlob(): Blob {
  return new Blob(['fake-image-bytes'], { type: 'image/jpeg' });
}

describe('useAuthenticatedImage', () => {
  beforeEach(() => {
    useAuthStore.setState({
      session: { token: 'real-token', user: { id: 'u1', email: 'a@b.com', name: 'A', avatarUrl: null } },
    });
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: vi.fn(() => 'blob:fake-object-url'),
      revokeObjectURL: vi.fn(),
    });
  });

  afterEach(() => {
    useAuthStore.setState({ session: null });
    vi.unstubAllGlobals();
  });

  it('returns null and makes no request when url is null', () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);

    const { result } = renderHook(() => useAuthenticatedImage(null));

    expect(result.current).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('fetches with the Authorization header and resolves a blob: URL', async () => {
    const fetchSpy = vi.fn().mockResolvedValue({ ok: true, blob: async () => fakeBlob() });
    vi.stubGlobal('fetch', fetchSpy);

    const { result } = renderHook(() =>
      useAuthenticatedImage('http://localhost:8000/manga/x/chapter/1/page/0/image'),
    );

    await waitFor(() => expect(result.current).toBe('blob:fake-object-url'));

    expect(fetchSpy).toHaveBeenCalledWith(
      'http://localhost:8000/manga/x/chapter/1/page/0/image',
      { headers: { Authorization: 'Bearer real-token' } },
    );
  });

  it('resolves to null on a non-ok response (e.g. the 401 a bare <img> tag would silently hit)', async () => {
    const fetchSpy = vi.fn().mockResolvedValue({ ok: false, status: 401 });
    vi.stubGlobal('fetch', fetchSpy);

    const { result } = renderHook(() =>
      useAuthenticatedImage('http://localhost:8000/manga/x/chapter/1/page/0/image'),
    );

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    expect(result.current).toBeNull();
  });

  it('omits the Authorization header when there is no session', async () => {
    useAuthStore.setState({ session: null });
    const fetchSpy = vi.fn().mockResolvedValue({ ok: true, blob: async () => fakeBlob() });
    vi.stubGlobal('fetch', fetchSpy);

    renderHook(() => useAuthenticatedImage('http://localhost:8000/manga/x/chapter/1/page/0/image'));

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    expect(fetchSpy).toHaveBeenCalledWith('http://localhost:8000/manga/x/chapter/1/page/0/image', {
      headers: {},
    });
  });
});
