"""Load test — Phase 10 P10.2: 100 concurrent readers (PRD F-4.4).

Simulates N concurrent authenticated reader sessions against the real
running backend: browse catalog -> open a chapter (dispatches
colorization, which fails at the GPU step per Open Issue #11 -- expected)
-> save reading progress -> read the library. Uses synthetic JWTs minted
locally (same secret/algorithm as the real backend) instead of a real
Google OAuth round-trip, since 100 real Google logins aren't feasible.

All virtual readers share a small pool of real MangaDex titles rather than
100 distinct ones, so repeat chapter opens exercise our own caching layer
instead of hammering MangaDex's live API once per virtual user.

Usage (from backend/, with its venv activated so httpx/pyjwt are on path):
    python ../scripts/load_test.py [--concurrency 100] [--base-url URL] [--shared-titles 4]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import jwt


def _load_jwt_secret() -> tuple[str, str]:
    """Read JWT_SECRET/JWT_ALGORITHM straight out of backend/.env.

    Mirrors src/config/security.py's signing config without importing the
    backend app itself (keeps this script a standalone client, not a
    process that boots the FastAPI app's full dependency graph).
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
    payload = {"sub": user_id, "iat": now, "exp": now + 3600}
    return jwt.encode(payload, secret, algorithm=algorithm)


@dataclass
class RequestStat:
    name: str
    status: int
    elapsed: float
    error: str | None = None


@dataclass
class Report:
    stats: list[RequestStat] = field(default_factory=list)

    def add(self, stat: RequestStat) -> None:
        self.stats.append(stat)

    def summary(self) -> str:
        by_name: dict[str, list[RequestStat]] = {}
        for s in self.stats:
            by_name.setdefault(s.name, []).append(s)

        def pct(latencies: list[float], p: float) -> float:
            if not latencies:
                return 0.0
            k = min(int(len(latencies) * p), len(latencies) - 1)
            return latencies[k]

        lines = [
            f"{'Endpoint':<32}{'Count':>7}{'2xx':>6}{'4xx':>6}{'5xx':>6}"
            f"{'Err':>6}{'p50ms':>8}{'p95ms':>8}{'p99ms':>8}{'maxms':>8}"
        ]
        total = 0
        total_bad = 0
        for name, items in by_name.items():
            total += len(items)
            latencies = sorted(i.elapsed * 1000 for i in items)
            c2 = sum(1 for i in items if 200 <= i.status < 300)
            c4 = sum(1 for i in items if 400 <= i.status < 500)
            c5 = sum(1 for i in items if i.status >= 500)
            cerr = sum(1 for i in items if i.status == 0)
            total_bad += c4 + c5 + cerr
            lines.append(
                f"{name:<32}{len(items):>7}{c2:>6}{c4:>6}{c5:>6}{cerr:>6}"
                f"{pct(latencies, 0.50):>8.0f}{pct(latencies, 0.95):>8.0f}"
                f"{pct(latencies, 0.99):>8.0f}{max(latencies, default=0):>8.0f}"
            )
        lines.append("")
        rate = (total_bad / total * 100) if total else 0.0
        lines.append(f"Total requests: {total}   Non-2xx/errored: {total_bad} ({rate:.1f}%)")
        return "\n".join(lines)


async def _timed(
    client: httpx.AsyncClient,
    report: Report,
    name: str,
    method: str,
    url: str,
    **kwargs: object,
) -> httpx.Response | None:
    start = time.perf_counter()
    try:
        resp = await client.request(method, url, **kwargs)  # type: ignore[arg-type]
        report.add(RequestStat(name=name, status=resp.status_code, elapsed=time.perf_counter() - start))
        return resp
    except httpx.HTTPError as exc:
        report.add(RequestStat(name=name, status=0, elapsed=time.perf_counter() - start, error=str(exc)))
        return None


async def _reader_session(
    client: httpx.AsyncClient,
    report: Report,
    base_url: str,
    secret: str,
    algorithm: str,
    anime_ids: list[str],
) -> None:
    user_id = str(uuid.uuid4())
    token = _mint_token(user_id, secret, algorithm)
    headers = {"Authorization": f"Bearer {token}"}

    await _timed(client, report, "GET /manga (browse)", "GET", f"{base_url}/manga", params={"limit": 20})

    anime_id = anime_ids[hash(user_id) % len(anime_ids)]

    await _timed(
        client,
        report,
        "GET /manga/{id}/chapter/1",
        "GET",
        f"{base_url}/manga/{anime_id}/chapter/1",
        headers=headers,
    )

    await _timed(
        client,
        report,
        "PATCH /manga/{id}/progress",
        "PATCH",
        f"{base_url}/manga/{anime_id}/progress",
        headers=headers,
        json={"chapter": "1", "page": 0},
    )

    await _timed(
        client,
        report,
        "GET /reading-status (library)",
        "GET",
        f"{base_url}/reading-status",
        headers=headers,
    )


async def _resolve_shared_titles(
    client: httpx.AsyncClient, base_url: str, count: int, secret: str, algorithm: str
) -> list[str]:
    """Pick `count` real popular MangaDex titles that actually have a chapter "1".

    Not every popular title's chapter numbering starts at "1" (or has any
    real hosted pages at all — some are licensed/external-only). Probing
    each candidate up front keeps the load test measuring our own
    concurrency handling instead of MangaDex data-availability quirks.
    """
    probe_headers = {"Authorization": f"Bearer {_mint_token('probe', secret, algorithm)}"}
    resp = await client.get(f"{base_url}/manga", params={"limit": count * 3})
    resp.raise_for_status()
    entries = resp.json()

    anime_ids: list[str] = []
    for entry in entries:
        if len(anime_ids) >= count:
            break
        detail = await client.get(f"{base_url}/manga/detail/{entry['id']}")
        detail.raise_for_status()
        anime_id = detail.json()["anime_id"]
        probe = await client.get(f"{base_url}/manga/{anime_id}/chapter/1", headers=probe_headers)
        if probe.status_code == 200:
            anime_ids.append(anime_id)
    return anime_ids


async def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 10 P10.2 load test — N concurrent readers")
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--shared-titles",
        type=int,
        default=4,
        help="Distinct real MangaDex titles shared across all virtual readers",
    )
    args = parser.parse_args()

    secret, algorithm = _load_jwt_secret()
    report = Report()

    async with httpx.AsyncClient(timeout=30.0) as client:
        print(f"Resolving {args.shared_titles} shared real MangaDex titles...")
        anime_ids = await _resolve_shared_titles(
            client, args.base_url, args.shared_titles, secret, algorithm
        )
        print(f"Using anime_ids: {anime_ids}\n")

        print(f"Firing {args.concurrency} concurrent reader sessions against {args.base_url} ...")
        start = time.perf_counter()
        await asyncio.gather(
            *[
                _reader_session(client, report, args.base_url, secret, algorithm, anime_ids)
                for _ in range(args.concurrency)
            ]
        )
        wall = time.perf_counter() - start

    print(f"\nDone in {wall:.2f}s wall-clock.\n")
    print(report.summary())


if __name__ == "__main__":
    asyncio.run(main())
