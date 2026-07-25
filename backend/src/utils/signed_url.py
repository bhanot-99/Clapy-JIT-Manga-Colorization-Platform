"""src/utils/signed_url.py

Purpose: HMAC-signed, expiring image URLs — the "keep the origin out of the
         authorization path" half of `streaming_technique.md` Step 5,
         applied to Clapy's own page-byte route.

         The problem this solves is concrete and was measured on this repo:
         `get_page_image` authorized every page fetch off an
         `Authorization: Bearer` header, but browsers never attach custom
         headers to a native `<img src>` load. The frontend therefore had to
         `fetch()` each page itself and hand `<img>` a `blob:` URL
         (`useAuthenticatedImage.ts`) — which buys correctness at the cost
         of the entire browser HTTP cache, since a `blob:` URL is
         per-document and uncacheable. Every page was re-downloaded on every
         view, and no CDN could ever sit in front of the route.

         Signing the URL instead moves authorization *into the URL*, minted
         once by the cheap JSON manifest call (`get_chapter_pages`). The
         bytes route then needs no request header, so `<img src>` loads it
         natively and the browser (and later an edge cache) can treat it
         like any other image.

         Deliberate design choice — the signature is NOT bound to a user.
         A per-user signature would make every URL unique per reader, which
         defeats shared caching at exactly the layer this technique exists
         to exploit (`streaming_technique.md` Step 4: one warmed edge entry
         serving everyone). The URL is therefore a short-lived bearer
         capability: anyone holding it can fetch that one page until it
         expires. This is the same trade S3/CloudFront presigned URLs make.
         `signed_url_ttl_seconds` bounds the exposure; the manifest call
         that mints them is still fully authenticated.

Phase: experimental (branch `experiment/backend`, Step A) — not part of the
       committed P0-P10 architecture. Graduating this to `main` needs an
       Architecture.md ADR per rules.md B10.
"""

from __future__ import annotations

import hmac
import time
from collections.abc import Mapping
from hashlib import sha256
from urllib.parse import urlencode

from src.config.settings import get_settings
from src.utils.exceptions import AuthenticationError

# Query params that carry the signature itself, and so cannot be part of the
# signed payload.
_SIG_PARAM = "sig"
_EXP_PARAM = "exp"


def bucketed_expiry(now: int, ttl_seconds: int) -> int:
    """Round *now* + *ttl_seconds* up to a shared window boundary.

    Why this exists (found while building Step B): `sig` and `exp` are part
    of the URL, so a naive `now + ttl` expiry mints a *different* URL on every
    chapter open. A browser or CDN cache keyed on the URL would then miss
    every single time, and Step B's cache headers would buy nothing for the
    repeat-view case they exist to fix.

    Quantizing the expiry makes every mint inside the same window produce a
    byte-identical URL, so the cache can actually hit. Same technique
    CloudFront signed URLs use for cacheable private content.

    The cost, stated plainly: a URL's real lifetime is now between one and two
    full windows rather than exactly `ttl_seconds`, so the bearer capability
    lives up to 2x longer than the nominal TTL. That is the trade being made
    for a cacheable URL; size `signed_url_ttl_seconds` with it in mind.
    """
    return ((now // ttl_seconds) + 2) * ttl_seconds


def _secret() -> str:
    """Signing key: a dedicated secret if configured, else the JWT secret.

    Falling back to `jwt_secret` keeps local/dev setups working with no new
    configuration, while letting a real deployment rotate image-URL signing
    independently of session tokens.
    """
    settings = get_settings()
    return settings.signed_url_secret or settings.jwt_secret


def _canonical(path: str, params: Mapping[str, str]) -> str:
    """Build the exact string that gets signed.

    Sorted-and-urlencoded so that mint-side (a Python dict) and verify-side
    (FastAPI's decoded `request.query_params`) produce byte-identical input
    from the same logical params, regardless of the order a client sends
    them in.

    Every param except `sig` is covered, `exp` included — so a holder can
    neither extend their own expiry nor repoint a valid signature at a
    different page, variant, or chapter.
    """
    encoded = urlencode(sorted((k, v) for k, v in params.items() if k != _SIG_PARAM))
    return f"{path}?{encoded}"


def compute_signature(path: str, params: Mapping[str, str]) -> str:
    """Return the hex HMAC-SHA256 signature for *path* + *params*."""
    return hmac.new(_secret().encode(), _canonical(path, params).encode(), sha256).hexdigest()


def build_signed_url(
    path: str,
    params: Mapping[str, str] | None = None,
    ttl_seconds: int | None = None,
    now: int | None = None,
) -> str:
    """Mint a signed, expiring URL for *path*.

    Args:
        path:         Backend-relative path (e.g. ``"/manga/x/chapter/1/page/0/image"``).
        params:       Content-selecting query params (e.g. ``variant``, ``chapter_id``).
                      Values must not contain ``&`` or ``=``; every real caller
                      passes UUIDs, small ints, or fixed literals.
        ttl_seconds:  Lifetime. Defaults to ``settings.signed_url_ttl_seconds``.
        now:          Unix-seconds override, for tests.

    Returns:
        ``"{path}?{params}&exp=...&sig=..."`` — loadable by a bare ``<img src>``,
        and byte-identical across repeat mints inside one expiry window (see
        `bucketed_expiry`), so it is a stable browser/CDN cache key.
    """
    settings = get_settings()
    ttl = ttl_seconds if ttl_seconds is not None else settings.signed_url_ttl_seconds
    issued_at = now if now is not None else int(time.time())

    signed_params = dict(params or {})
    signed_params[_EXP_PARAM] = str(bucketed_expiry(issued_at, ttl))
    signature = compute_signature(path, signed_params)

    query = urlencode(sorted(signed_params.items()))
    return f"{path}?{query}&{_SIG_PARAM}={signature}"


def verify_signed_url(
    path: str,
    params: Mapping[str, str],
    now: int | None = None,
) -> None:
    """Validate the signature and expiry on an incoming request.

    Args:
        path:   Request path, as routed.
        params: The request's query params, decoded.
        now:    Unix-seconds override, for tests.

    Raises:
        AuthenticationError: No signature present, malformed/absent `exp`,
                             signature mismatch, or expired. The caller
                             decides the HTTP status — this layer stays
                             transport-agnostic.
    """
    signature = params.get(_SIG_PARAM)
    if not signature:
        raise AuthenticationError("Missing URL signature.")

    raw_exp = params.get(_EXP_PARAM)
    if raw_exp is None:
        raise AuthenticationError("Signed URL is missing an expiry.")
    try:
        expires_at = int(raw_exp)
    except ValueError as exc:
        raise AuthenticationError("Signed URL has a malformed expiry.") from exc

    # Signature first, expiry second: `exp` is inside the signed payload, so
    # checking it before the signature would be reading an unverified claim.
    if not hmac.compare_digest(compute_signature(path, params), signature):
        raise AuthenticationError("Invalid URL signature.")

    current = now if now is not None else int(time.time())
    if expires_at < current:
        raise AuthenticationError("Signed URL has expired.")


def is_signed(params: Mapping[str, str]) -> bool:
    """True if *params* carry a signature at all.

    Lets the bytes route tell "this caller is using a signed URL, verify it"
    apart from "this caller is using the header-auth path", which keeps the
    old path working while the experiment is measured against it.
    """
    return bool(params.get(_SIG_PARAM))
