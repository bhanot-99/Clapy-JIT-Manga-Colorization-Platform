"""Pytest fixtures shared across the test suite."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.main import create_app


@pytest.fixture
def app():
    """Fresh FastAPI app for each test."""
    return create_app()


@pytest.fixture
def client(app):
    """Synchronous test client."""
    return TestClient(app)
