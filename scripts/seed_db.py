"""Database seed script — Phase 10 P10.9 (PRD: demo-readiness).

Populates a fresh deployment with real, working demo content: 5 real
MangaDex titles, 3 chapters warmed each. "Warmed" means opened for real
through the live backend (`GET /manga/{anime_id}/chapter/{n}`) as an
actual reader would — this dispatches real colorization jobs (which fail
at the GPU step per Open Issue #11, expected in this environment) and
triggers real lookahead, real B&W-proxy caching, and a real
`reading_status` row, exactly like a genuine first-time read. No direct
DB writes, no synthetic anime_metadata rows — every row this script
creates is a byproduct of a real API call, same "no mocking" pattern as
`scripts/load_test.py` (P10.2).

Requires the backend running (`make dev-up && make dev-backend`, or
`./scripts/run_all.sh`) and its `.venv` active for `httpx`/`pyjwt`.

Usage (from backend/, with its venv activated):
    python ../scripts/seed_db.py [--base-url URL] [--titles 5] [--chapters 3]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time
import uuid
from pathlib import Path

import httpx
import jwt


def _load_jwt_secret() -> tuple[str, str]:
    """Read JWT_SECRET/JWT_ALGORITHM straight out of backend/.env.

    Mirrors scripts/load_test.py's own helper — a standalone client script
    shouldn't import and boot the full backend app just to sign a token.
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


def _mint_token(user_id: str, secret: str, algorithm: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": user_id, "iat": now, "exp": now + 3600}, secret, algorithm=algorithm
    )


async def _seed_one_title(
    client: httpx.AsyncClient,
    base_url: str,
    headers: dict[str, str],
    entry: dict,
    chapter_count: int,
) -> dict:
    """Get-or-create the local anime_metadata row, then open up to
    *chapter_count* chapters for real.

    Returns a summary dict for the closing report. Never raises — a single
    title's MangaDex quirk (licensing gaps, non-"1"-based numbering) must
    not abort the rest of the seed run (fail open, Architecture.md #5).
    """
    title = entry["title"]
    result: dict = {
        "title": title,
        "external_id": entry["id"],
        "anime_id": None,
        "chapters_warmed": [],
    }

    detail = await client.get(f"{base_url}/manga/detail/{entry['id']}")
    if detail.status_code != 200:
        result["error"] = f"detail fetch failed ({detail.status_code})"
        return result

    anime_id = detail.json()["anime_id"]
    result["anime_id"] = anime_id

    for n in range(1, chapter_count + 1):
        resp = await client.get(
            f"{base_url}/manga/{anime_id}/chapter/{n}", headers=headers, timeout=30.0
        )
        if resp.status_code == 200:
            page_count = len(resp.json().get("pages", []))
            result["chapters_warmed"].append({"chapter": n, "pages": page_count})
        else:
            # Not every title numbers chapters "1", "2", "3" (or has that
            # many real hosted pages) -- stop at the first miss rather than
            # probing further; whatever warmed so far is still a real win.
            break

    return result


async def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 10 P10.9 demo seed script")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--titles", type=int, default=5, help="How many real MangaDex titles to seed"
    )
    parser.add_argument(
        "--chapters", type=int, default=3, help="Chapters to warm per title"
    )
    args = parser.parse_args()

    secret, algorithm = _load_jwt_secret()
    demo_user_id = f"demo-seed-{uuid.uuid4().hex[:8]}"
    headers = {
        "Authorization": f"Bearer {_mint_token(demo_user_id, secret, algorithm)}"
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        print(
            f"Fetching {args.titles * 3} candidate popular titles from {args.base_url}/manga..."
        )
        resp = await client.get(
            f"{args.base_url}/manga", params={"limit": args.titles * 3}
        )
        resp.raise_for_status()
        candidates = resp.json()

        results = []
        for entry in candidates:
            if len(results) >= args.titles:
                break
            print(f"  seeding: {entry['title']!r}...")
            result = await _seed_one_title(
                client, args.base_url, headers, entry, args.chapters
            )
            if result.get("anime_id") and result["chapters_warmed"]:
                results.append(result)

    print("\n" + "=" * 70)
    print(f"Seeded {len(results)} title(s) as demo user {demo_user_id}:\n")
    for r in results:
        chs = ", ".join(
            f"ch.{c['chapter']} ({c['pages']}pg)" for c in r["chapters_warmed"]
        )
        print(f"  {r['title']}")
        print(f"    anime_id: {r['anime_id']}")
        print(f"    warmed:   {chs}")
    if len(results) < args.titles:
        print(
            f"\nNote: only {len(results)}/{args.titles} candidates had usable real chapters "
            "(MangaDex licensing/numbering gaps are expected, not a bug)."
        )
    print(
        "\nColorization jobs were dispatched for real but will fail at the GPU step "
        "in this environment (Open Issue #11 — no GPU/weights configured); pages "
        "fall back to B&W, same as any real chapter open here."
    )


if __name__ == "__main__":
    asyncio.run(main())
