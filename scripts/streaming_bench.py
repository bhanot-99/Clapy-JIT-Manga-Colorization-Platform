"""Streaming-delivery benchmark — branch `experiment/backend`, Step A.

Measures the two page-byte delivery paths against one running backend so the
change in `streaming_technique.md` Step 2/5 can be judged on numbers instead
of intuition:

  header path  (pre-change)  — Authorization: Bearer <jwt>, signature stripped
  signed path  (post-change) — URL carries its own HMAC, no request header

Both paths stay live in the backend (`allow_signed_url_or_jwt`), so this runs
them back to back against the same process, same cache state, same title —
no rebuild, no branch switching, no cross-run drift.

What this can and cannot see, stated plainly:

  * It measures server-side cost honestly: manifest latency, per-page TTFB,
    total bytes, cold vs. warm.
  * It CANNOT measure the main win. The signed path's real payoff is that a
    browser can load the URL in a native <img> and reuse its own HTTP cache,
    where the header path forced a JS fetch into an uncacheable `blob:` URL.
    An httpx client has no such cache, so the structural result this script
    reports for that is binary: does the route serve bytes with no request
    header at all (`headerless_ok`). Browser-side cache behaviour needs a
    real browser.

Usage (from backend/, with its venv active so httpx/pyjwt are importable):
    python ../scripts/streaming_bench.py [--base-url URL] [--anime-id UUID]
                                         [--chapter 1] [--repeats 3]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

import httpx
import jwt


def _load_jwt_secret() -> tuple[str, str]:
    """Read JWT_SECRET/JWT_ALGORITHM out of backend/.env.

    Same standalone-client approach as `scripts/load_test.py` — mints tokens
    with the backend's own secret without booting the FastAPI app.
    """
    env_path = Path(__file__).resolve().parent.parent / "backend" / ".env"
    secret = None
    algorithm = "HS256"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("JWT_SECRET="):
                secret = line.split("=", 1)[1].strip()
            elif line.startswith("JWT_ALGORITHM="):
                algorithm = line.split("=", 1)[1].strip()
    if not secret:
        secret = os.environ.get("JWT_SECRET", "change_me_in_production")
    return secret, algorithm


def _mint_token(secret: str, algorithm: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": str(uuid.uuid4()), "iat": now, "exp": now + 3600},
        secret,
        algorithm=algorithm,
    )


def _strip_signature(url: str) -> str:
    """Reduce a signed URL to the unsigned form the header path would use.

    Lets one manifest response drive both measurements: the content-selecting
    params (`variant`, `chapter_id`) are kept, the authorization params
    (`sig`, `exp`) dropped.
    """
    parsed = urlparse(url)
    params = [(k, v) for k, v in parse_qsl(parsed.query) if k not in ("sig", "exp")]
    return f"{parsed.path}?{urlencode(params)}"


@dataclass
class PathResult:
    """Timings for one delivery path over one chapter.

    `first_pass_ms` is deliberately not called "cold": only whichever path
    runs first pays the real cold-cache cost (an origin fetch from MangaDex).
    The second path inherits a warm Redis cache, so the only fair
    cross-path comparison is repeat_ms vs repeat_ms — see `main`'s ordering
    comment.
    """

    name: str
    first_pass_ms: list[float] = field(default_factory=list)
    repeat_ms: list[float] = field(default_factory=list)
    total_bytes: int = 0
    failures: int = 0
    headerless_ok: bool = False
    ran_against_cold_cache: bool = False

    def summary(self) -> str:
        def stats(samples: list[float]) -> str:
            if not samples:
                return "n/a"
            ordered = sorted(samples)
            p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
            return (
                f"median {statistics.median(ordered):7.1f}ms  "
                f"p95 {p95:7.1f}ms  "
                f"total {sum(ordered) / 1000:5.2f}s"
            )

        cache_state = (
            "cold cache" if self.ran_against_cold_cache else "cache already warm"
        )
        return (
            f"  {self.name:<14} pass 1 ({cache_state}): {stats(self.first_pass_ms)}\n"
            f"  {'':<14} repeats (warm):          {stats(self.repeat_ms)}\n"
            f"  {'':<14} {self.total_bytes / 1024:.0f} KiB over "
            f"{len(self.first_pass_ms)} pages, {self.failures} failure(s), "
            f"headerless={self.headerless_ok}"
        )


async def _timed_get(
    client: httpx.AsyncClient, url: str, headers: dict[str, str]
) -> tuple[float, int, int]:
    """GET *url*, returning (elapsed_ms, status_code, byte_count)."""
    started = time.perf_counter()
    response = await client.get(url, headers=headers)
    body = await response.aread()
    return (time.perf_counter() - started) * 1000, response.status_code, len(body)


async def _measure_path(
    client: httpx.AsyncClient,
    name: str,
    urls: list[str],
    headers: dict[str, str],
    repeats: int,
    cold_cache: bool,
) -> PathResult:
    result = PathResult(name=name, ran_against_cold_cache=cold_cache)

    for url in urls:
        elapsed, status, size = await _timed_get(client, url, headers)
        if status != 200:
            result.failures += 1
            continue
        result.first_pass_ms.append(elapsed)
        result.total_bytes += size

    for _ in range(max(0, repeats - 1)):
        for url in urls:
            elapsed, status, _size = await _timed_get(client, url, headers)
            if status == 200:
                result.repeat_ms.append(elapsed)

    result.headerless_ok = (
        not headers and result.failures == 0 and bool(result.first_pass_ms)
    )
    return result


async def _pick_target(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> tuple[str, str] | None:
    """Resolve a real readable title to benchmark: (anime_id, first_chapter).

    Follows the same two hops Browse does, because they carry different ids:
    `GET /manga` lists MangaDex external ids, and only `GET /manga/detail/
    {external_id}` get-or-creates the local `anime_metadata.id` the reader
    routes key on — plus reports which chapter is actually readable, so this
    never benchmarks a licensed-only title that 404s.
    """
    listing = await client.get("/manga", headers=headers, params={"limit": 10})
    if listing.status_code != 200:
        print(f"! GET /manga returned {listing.status_code}: {listing.text[:200]}")
        return None

    for entry in listing.json():
        external_id = entry.get("id")
        if not external_id:
            continue
        detail = await client.get(f"/manga/detail/{external_id}", headers=headers)
        if detail.status_code != 200:
            continue
        body = detail.json()
        anime_id, first_chapter = body.get("anime_id"), body.get("first_chapter")
        if anime_id and first_chapter:
            print(f"title: {body.get('title')!r}")
            return str(anime_id), str(first_chapter)

    print("! No listed title resolved to a readable chapter.")
    return None


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--anime-id", default=None, help="Skip catalog lookup and use this id."
    )
    parser.add_argument(
        "--chapter", default=None, help="Chapter label (default: first readable)."
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=3,
        help="Fetches per page; run 1 is cold, the rest warm.",
    )
    args = parser.parse_args()

    secret, algorithm = _load_jwt_secret()
    headers = {"Authorization": f"Bearer {_mint_token(secret, algorithm)}"}

    async with httpx.AsyncClient(base_url=args.base_url, timeout=60.0) as client:
        if args.anime_id:
            anime_id, chapter = args.anime_id, (args.chapter or "1")
        else:
            target = await _pick_target(client, headers)
            if target is None:
                print("! Nothing readable to benchmark — pass --anime-id explicitly.")
                return
            anime_id, chapter = target
            chapter = args.chapter or chapter

        print(f"anime_id={anime_id}  chapter={chapter}  base={args.base_url}\n")

        # ── The manifest call (streaming_technique.md Step 2) ──────────────
        started = time.perf_counter()
        manifest = await client.get(
            f"/manga/{anime_id}/chapter/{chapter}", headers=headers
        )
        manifest_ms = (time.perf_counter() - started) * 1000

        if manifest.status_code != 200:
            print(
                f"! chapter open returned {manifest.status_code}: {manifest.text[:300]}"
            )
            return

        pages = manifest.json()["pages"]
        signed_urls = [p["bw_url"] for p in pages]
        is_signed = any("sig=" in u for u in signed_urls)
        print(
            f"manifest: {manifest_ms:.0f}ms for {len(pages)} pages, signed={is_signed}"
        )
        print(f"manifest size: {len(manifest.content)} bytes\n")

        if not is_signed:
            print(
                "! Manifest URLs are unsigned — ENABLE_SIGNED_IMAGE_URLS is off, so only\n"
                "  the header path can be measured. Set it true and re-run to compare.\n"
            )

        unsigned_urls = [_strip_signature(u) for u in signed_urls]

        # Header path first: it populates the server-side caches, so the
        # signed path that follows is measured warm. Reporting the reverse
        # order would flatter the signed path with a cold-vs-warm artifact
        # rather than a real difference.
        header_result = await _measure_path(
            client, "header+jwt", unsigned_urls, headers, args.repeats, cold_cache=True
        )
        signed_result = await _measure_path(
            client, "signed-url", signed_urls, {}, args.repeats, cold_cache=False
        )

        print("per-page image fetches:")
        print(header_result.summary())
        print(signed_result.summary())

        header_warm = (
            statistics.median(header_result.repeat_ms)
            if header_result.repeat_ms
            else 0.0
        )
        signed_warm = (
            statistics.median(signed_result.repeat_ms)
            if signed_result.repeat_ms
            else 0.0
        )
        origin_seconds_per_view = (
            sum(signed_result.repeat_ms) / max(1, args.repeats - 1) / 1000
        )

        print(
            f"\nfair comparison (warm vs warm): header {header_warm:.1f}ms/page "
            f"vs signed {signed_warm:.1f}ms/page"
        )
        print(
            "\nnote: near-equal timings are the expected result — Step A moves *where*\n"
            "authorization lives, not how fast the origin serves. The win is that\n"
            f"headerless={signed_result.headerless_ok} lets a native <img> load these URLs, so the\n"
            "browser cache (and later a CDN edge) can serve repeat views without\n"
            "touching this origin at all. Measure that in a browser, not here."
        )
        print(
            "\nwhat this run says about the remaining steps:\n"
            f"  pass 1 spent {sum(header_result.first_pass_ms) / 1000:.1f}s serialized through "
            f"this origin for {header_result.total_bytes / 1024:.0f} KiB\n"
            "    -> the case for Step C (client fetches B&W direct from the @Home node)\n"
            f"  each warm repeat view still costs {origin_seconds_per_view:.2f}s of origin "
            "round-trips\n"
            "    -> the case for Step B (immutable cache headers make that zero)"
        )


if __name__ == "__main__":
    asyncio.run(main())
