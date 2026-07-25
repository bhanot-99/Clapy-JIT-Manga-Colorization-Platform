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

  describe('signed URLs (experiment/backend Step A)', () => {
    const SIGNED =
      'http://localhost:8000/manga/x/chapter/1/page/0/image?variant=bw&exp=9999999999&sig=abc123';

    it('passes a signed URL straight through without fetching it', () => {
      const fetchSpy = vi.fn();
      vi.stubGlobal('fetch', fetchSpy);

      const { result } = renderHook(() => useAuthenticatedImage(SIGNED));

      // The entire point: no fetch, no blob, no second copy of the bytes —
      // <img src> loads this itself, so the browser HTTP cache applies.
      expect(result.current).toBe(SIGNED);
      expect(fetchSpy).not.toHaveBeenCalled();
    });

    it('returns a signed URL synchronously on first render', () => {
      vi.stubGlobal('fetch', vi.fn());

      const { result } = renderHook(() => useAuthenticatedImage(SIGNED));

      // No null-then-resolve flash: the reader can render the real image on
      // the first paint instead of a placeholder.
      expect(result.current).not.toBeNull();
    });

    it('passes a signed URL through even with no session', () => {
      useAuthStore.setState({ session: null });
      const fetchSpy = vi.fn();
      vi.stubGlobal('fetch', fetchSpy);

      const { result } = renderHook(() => useAuthenticatedImage(SIGNED));

      expect(result.current).toBe(SIGNED);
      expect(fetchSpy).not.toHaveBeenCalled();
    });

    it('passes a third-party MangaDex @Home URL through without our token', () => {
      // Step C: bwDirectUrl points at a CDN node, not at us. Sending our Bearer
      // token there would leak it to a third party and trip CORS on preflight.
      const fetchSpy = vi.fn();
      vi.stubGlobal('fetch', fetchSpy);
      const direct = 'https://uploads.mangadex.org/data-saver/hash/p0.jpg';

      const { result } = renderHook(() => useAuthenticatedImage(direct));

      expect(result.current).toBe(direct);
      expect(fetchSpy).not.toHaveBeenCalled();
    });

    it('still fetches an unsigned URL that merely has other query params', async () => {
      const fetchSpy = vi.fn().mockResolvedValue({ ok: true, blob: async () => fakeBlob() });
      vi.stubGlobal('fetch', fetchSpy);
      const unsigned = 'http://localhost:8000/manga/x/chapter/1/page/0/image?variant=bw&chapter_id=c1';

      const { result } = renderHook(() => useAuthenticatedImage(unsigned));

      await waitFor(() => expect(result.current).toBe('blob:fake-object-url'));
      expect(fetchSpy).toHaveBeenCalledWith(unsigned, {
        headers: { Authorization: 'Bearer real-token' },
      });
    });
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
