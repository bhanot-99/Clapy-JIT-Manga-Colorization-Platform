"""tests/unit/test_phase6_admin.py

P6.14 — Targeted tests for the admin router: DNA re-extraction trigger and
colorized-page cache purge, plus the CacheManager.purge_manga it's built on.

PRD: F-1.11, F-4.1, F-4.9
Phase: P6.14
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config.security import create_access_token
from src.routers.admin import router as admin_router
from src.services import cache_manager as cache_manager_module
from src.services.cache_manager import CacheManager


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(admin_router)
    return TestClient(app)


# ── CacheManager.purge_manga ──────────────────────────────────────────────────


class TestPurgeManga:
    @pytest.mark.asyncio
    async def test_purge_whole_manga_deletes_all_matching_keys(self, monkeypatch):
        fake_client = MagicMock()

        async def _scan_iter(match: str):
            for key in [b"color:manga-1:5:1", b"color:manga-1:5:2"]:
                yield key

        fake_client.scan_iter = _scan_iter
        fake_client.delete = AsyncMock(return_value=2)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        deleted = await CacheManager().purge_manga("manga-1")

        assert deleted == 2
        fake_client.delete.assert_awaited_once_with(b"color:manga-1:5:1", b"color:manga-1:5:2")

    @pytest.mark.asyncio
    async def test_purge_scoped_to_chapter_uses_chapter_pattern(self, monkeypatch):
        fake_client = MagicMock()
        captured_pattern = {}

        async def _scan_iter(match: str):
            captured_pattern["match"] = match
            return
            yield  # pragma: no cover -- makes this an async generator with no items

        fake_client.scan_iter = _scan_iter
        fake_client.delete = AsyncMock(return_value=0)
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        deleted = await CacheManager().purge_manga("manga-1", chapter="5")

        assert deleted == 0
        assert captured_pattern["match"] == "color:manga-1:5:*"

    @pytest.mark.asyncio
    async def test_purge_no_matches_returns_zero_without_calling_delete(self, monkeypatch):
        fake_client = MagicMock()

        async def _scan_iter(match: str):
            return
            yield  # pragma: no cover

        fake_client.scan_iter = _scan_iter
        fake_client.delete = AsyncMock()
        fake_client.aclose = AsyncMock()
        monkeypatch.setattr(
            cache_manager_module.aioredis.Redis, "from_url", MagicMock(return_value=fake_client)
        )

        deleted = await CacheManager().purge_manga("manga-1")

        assert deleted == 0
        fake_client.delete.assert_not_called()


# ── /admin/reindex/{anime_id} ─────────────────────────────────────────────────


class TestAdminReindexRoute:
    def test_requires_authentication(self):
        response = _client().post("/admin/reindex/anime-1")
        assert response.status_code == 401

    def test_dispatches_extraction_task_with_manifest_convention(self, monkeypatch):
        import src.routers.admin as admin_module

        mock_result = MagicMock(id="task-123")
        mock_apply_async = MagicMock(return_value=mock_result)
        monkeypatch.setattr(admin_module.extract_dna_batch, "apply_async", mock_apply_async)

        token = create_access_token(user_id="admin-1")
        response = _client().post(
            "/admin/reindex/anime-1", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == 200
        body = response.json()
        assert body["anime_id"] == "anime-1"
        assert body["celery_task_id"] == "task-123"
        assert body["manifest_path"].endswith("anime-1/manifest.json")
        mock_apply_async.assert_called_once_with(
            kwargs={"anime_id": "anime-1", "manifest_path": body["manifest_path"]},
            queue="extraction",
        )


# ── /admin/cache/purge ────────────────────────────────────────────────────────


class TestAdminCachePurgeRoute:
    def test_requires_authentication(self):
        response = _client().post("/admin/cache/purge", json={"manga_id": "manga-1"})
        assert response.status_code == 401

    def test_purges_via_cache_manager(self, monkeypatch):
        monkeypatch.setattr(CacheManager, "purge_manga", AsyncMock(return_value=7))

        token = create_access_token(user_id="admin-1")
        response = _client().post(
            "/admin/cache/purge",
            json={"manga_id": "manga-1", "chapter": "5"},
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        assert response.json() == {"manga_id": "manga-1", "chapter": "5", "deleted": 7}

    def test_accepts_api_key_instead_of_jwt(self, monkeypatch):
        from src.config.settings import get_settings

        monkeypatch.setattr(CacheManager, "purge_manga", AsyncMock(return_value=0))

        response = _client().post(
            "/admin/cache/purge",
            json={"manga_id": "manga-1"},
            headers={"X-API-Key": get_settings().api_key},
        )

        assert response.status_code == 200
