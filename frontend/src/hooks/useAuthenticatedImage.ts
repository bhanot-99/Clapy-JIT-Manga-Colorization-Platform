'use client';

import { useEffect, useState } from 'react';

import { API_BASE_URL } from '@/lib/api';
import { useAuthStore } from '@/store/useAuthStore';

/**
 * Resolves a backend image URL into something an `<img>` tag can render.
 *
 * Two paths, picked off the URL itself:
 *
 * 1. **Signed or third-party URL** (carries a `sig` param — `utils/signed_url.py`, the
 *    `experiment/backend` Step A change): returned unchanged. The URL
 *    already carries its own authorization, so `<img src>` loads it
 *    natively and the browser's own HTTP cache, connection reuse, and
 *    off-main-thread decode all apply. No fetch, no blob, no double copy
 *    of every page in memory.
 * 2. **Unsigned URL** (`enable_signed_image_urls=false`): the original
 *    fetch-into-a-blob path below, kept so both delivery paths stay
 *    measurable against one backend.
 *
 * Original problem statement for path 2, retained because it is *why* path
 * 1 exists:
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
/** True if a backend image URL carries its own HMAC authorization. */
function isSignedUrl(url: string): boolean {
  const query = url.slice(url.indexOf('?') + 1);
  return new URLSearchParams(query).has('sig');
}

/**
 * True if `url` needs this hook's fetch-with-a-header workaround at all.
 *
 * Only unsigned URLs *on our own API* do. A MangaDex @Home direct URL
 * (`bw_direct_url`, experiment Step C) is neither ours nor signed — sending it
 * our Bearer token would leak the token to a third party and trip CORS on the
 * preflight, so it must pass straight through to `<img>` like any other
 * public image on the web.
 */
function needsHeaderAuth(url: string): boolean {
  return url.startsWith(API_BASE_URL) && !isSignedUrl(url);
}

export function useAuthenticatedImage(url: string | null): string | null {
  const token = useAuthStore((state) => state.session?.token);
  const passThrough = url !== null && !needsHeaderAuth(url);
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
    if (!url || passThrough) return;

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
  }, [url, token, passThrough]);

  if (passThrough) return url;
  return url && resolved.url === url ? resolved.blobUrl : null;
}
