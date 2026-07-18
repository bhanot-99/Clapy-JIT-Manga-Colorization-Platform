"""Tests for the health router endpoints.

Phase 1 P1.15.

Tests:
  - GET /health/live  → 200, status=alive, timestamp present
  - GET /health/ready → 200 or 503, checks dict present
  - GET /health/full  → 200 or 503, version + env + checks present
  - X-Request-ID propagated in every response
  - Error responses are structured JSON (not stack traces)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


# ── /health/live ───────────────────────────────────────────────────────────────


def test_health_live_returns_200(client: TestClient) -> None:
    """GET /health/live → 200 with status=alive."""
    resp = client.get("/health/live")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "alive"
    assert "timestamp" in body


def test_health_live_has_request_id_header(client: TestClient) -> None:
    """Response always echoes X-Request-ID."""
    resp = client.get("/health/live")
    assert "x-request-id" in resp.headers


def test_health_live_accepts_caller_request_id(client: TestClient) -> None:
    """Caller-supplied X-Request-ID is echoed back unchanged."""
    rid = "my-custom-correlation-id-123"
    resp = client.get("/health/live", headers={"X-Request-ID": rid})
    assert resp.headers.get("x-request-id") == rid


# ── /health/ready ──────────────────────────────────────────────────────────────


def test_health_ready_returns_checks_dict(client: TestClient) -> None:
    """GET /health/ready returns a 'checks' dict regardless of outcome."""
    resp = client.get("/health/ready")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert "status" in body
    assert "checks" in body
    assert "database" in body["checks"]
    assert "redis" in body["checks"]


def test_health_ready_status_matches_http_code(client: TestClient) -> None:
    """status=ready ↔ 200; status=not_ready ↔ 503."""
    resp = client.get("/health/ready")
    body = resp.json()
    if resp.status_code == 200:
        assert body["status"] == "ready"
    else:
        assert body["status"] == "not_ready"


# ── /health/full ───────────────────────────────────────────────────────────────


def test_health_full_returns_version_and_env(client: TestClient) -> None:
    """GET /health/full includes version and env fields."""
    resp = client.get("/health/full")
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert "version" in body
    assert "env" in body
    assert "checks" in body
    assert "status" in body


def test_health_full_status_matches_http_code(client: TestClient) -> None:
    """status=healthy ↔ 200; status=degraded ↔ 503."""
    resp = client.get("/health/full")
    body = resp.json()
    if resp.status_code == 200:
        assert body["status"] == "healthy"
    else:
        assert body["status"] == "degraded"


# ── Root + legacy /health/live ─────────────────────────────────────────────────


def test_root_returns_operational(client: TestClient) -> None:
    """GET / returns status=operational with service metadata."""
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "operational"
    assert "version" in body
    assert "env" in body


# ── Error response shape ───────────────────────────────────────────────────────


def test_404_returns_structured_json(client: TestClient) -> None:
    """Unknown routes return a structured JSON error, not an HTML page."""
    resp = client.get("/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body
    assert "message" in body
    assert "request_id" in body
