'use client';

import { useEffect, useState } from 'react';

import { useAuthStore } from '@/store/useAuthStore';

/**
 * Resolves a backend image URL that requires a Bearer JWT (`reader.py`'s
 * `get_page_image` — every real B&W/colorized page byte) into a same-origin
 * `blob:` URL an `<img>` tag can render.
 *
 * Real bug this closes: a plain `<img src="http://.../page/0/image">`
 * never sends the app's Authorization header — browsers don't attach
 * custom headers to native image loads — so every real page request 401'd
 * silently and `PageView`/`SkeletonPage` always fell back to `PanelArt`'s
 * placeholder art, regardless of chapter or page (confirmed live: `curl`
 * with the header returns a real JPEG, without it a real 401). Fetching
 * the bytes ourselves (same Authorization pattern as `lib/api.ts`'s
 * `apiFetch`) and handing `<img>` an object URL sidesteps that entirely,
 * and never puts the token in a URL/log/browser-history the way a
 * query-param token would.
 *
 * Returns `null` while unresolved, unauthenticated, or on any fetch
 * failure — callers already have a placeholder fallback for a `null`
 * image URL (`PanelArt`), so no separate error state is needed here.
 */
export function useAuthenticatedImage(url: string | null): string | null {
  const token = useAuthStore((state) => state.session?.token);
  // Tags the resolved blob with the `url` it came from, so a still-in-flight
  // fetch for a *new* url can never be mistaken for the previous one — the
  // return below only trusts `resolved.blobUrl` when `resolved.url === url`.
  // Doing it this way (rather than an eagerly-reset `setBlobUrl(null)` for
  // the "no url" case) avoids a synchronous setState call in the effect body.
  const [resolved, setResolved] = useState<{ url: string | null; blobUrl: string | null }>({
    url: null,
    blobUrl: null,
  });

  useEffect(() => {
    if (!url) return;

    let cancelled = false;
    let objectUrl: string | null = null;

    fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((response) => {
        if (!response.ok) throw new Error(`Image fetch failed: ${response.status}`);
        return response.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setResolved({ url, blobUrl: objectUrl });
      })
      .catch(() => {
        if (!cancelled) setResolved({ url, blobUrl: null });
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url, token]);

  return url && resolved.url === url ? resolved.blobUrl : null;
}
