"""Smoke test: FastAPI app boots and exposes health probe."""

from __future__ import annotations


def test_root_returns_200_and_app_metadata(client):
    """GET / returns service metadata."""
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "operational"
    assert "version" in body
    assert "env" in body


def test_health_live_returns_alive(client):
    """GET /health/live returns 200 with status=alive."""
    response = client.get("/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "alive"
    assert "timestamp" in body
