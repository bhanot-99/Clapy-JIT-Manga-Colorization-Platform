"""tests/unit/test_phase6_completion.py

P6.7-P6.12 — Targeted tests closing out the observability/security half of
Caching, Delivery, & Observability:
  - Worker-side Prometheus HTTP server hook (P6.7).
  - Distributed log correlation across FastAPI <-> Celery (P6.10).
  - OpenTelemetry tracing, opt-in (P6.9).
  - Rate limiting middleware, slowapi-backed (P6.11).
  - Combined JWT-or-API-key auth dependency (P6.12).

Grafana dashboards + provisioning (P6.8) and the prometheus.yml scrape
config (P6.7's other half) are static infra files, not covered here.

PRD: F-4.6, F-4.7, F-4.9
Phase: P6.7, P6.9, P6.10, P6.11, P6.12
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import structlog
from celery.app.task import Context
from fastapi import FastAPI
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from src.config import celery as celery_config_module
from src.config import tracing as tracing_module
from src.config.security import create_access_token, require_authenticated
from src.config.settings import Settings, get_settings
from src.middleware.rate_limit import install_rate_limiting
from src.utils.correlation import bind_task_request_id, dispatch_headers, get_current_request_id


class _FakeTask:
    """Minimal stand-in for a bound Celery task's `self`."""

    def __init__(self, request: Context) -> None:
        self.request = request


# ── P6.10 — utils/correlation.py ─────────────────────────────────────────────


class TestCorrelation:
    def teardown_method(self) -> None:
        structlog.contextvars.clear_contextvars()

    def test_get_current_request_id_returns_none_outside_a_request(self):
        structlog.contextvars.clear_contextvars()
        assert get_current_request_id() is None

    def test_get_current_request_id_reads_bound_contextvar(self):
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id="req-abc")
        assert get_current_request_id() == "req-abc"

    def test_dispatch_headers_uses_explicit_id(self):
        assert dispatch_headers(request_id="explicit-1") == {"request_id": "explicit-1"}

    def test_dispatch_headers_falls_back_to_current_context(self):
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id="ctx-1")
        assert dispatch_headers() == {"request_id": "ctx-1"}

    def test_dispatch_headers_empty_when_nothing_available(self):
        structlog.contextvars.clear_contextvars()
        assert dispatch_headers() == {}

    def test_bind_task_request_id_binds_from_task_headers(self):
        structlog.contextvars.clear_contextvars()
        task = _FakeTask(Context(request_id="from-task"))

        result = bind_task_request_id(task)

        assert result == "from-task"
        assert get_current_request_id() == "from-task"

    def test_bind_task_request_id_clears_stale_context_when_absent(self):
        structlog.contextvars.bind_contextvars(request_id="stale-from-prior-task")
        task = _FakeTask(Context())

        result = bind_task_request_id(task)

        assert result is None
        assert get_current_request_id() is None


# ── P6.7 — Celery worker-side Prometheus HTTP server ─────────────────────────


class TestWorkerMetricsServer:
    def test_starts_server_on_configured_port(self, monkeypatch):
        mock_start = MagicMock()
        monkeypatch.setattr(celery_config_module, "start_http_server", mock_start)

        celery_config_module._start_worker_metrics_server()

        mock_start.assert_called_once_with(celery_config_module._settings.worker_metrics_port)

    def test_bind_failure_is_logged_not_raised(self, monkeypatch):
        monkeypatch.setattr(
            celery_config_module,
            "start_http_server",
            MagicMock(side_effect=OSError("port in use")),
        )

        celery_config_module._start_worker_metrics_server()  # must not raise


# ── P6.9 — OpenTelemetry tracing (opt-in) ────────────────────────────────────


class TestTracing:
    def test_disabled_by_default_is_a_no_op(self, monkeypatch):
        mock_instrument = MagicMock()
        monkeypatch.setattr(tracing_module.FastAPIInstrumentor, "instrument_app", mock_instrument)
        app = FastAPI()

        tracing_module.setup_tracing(app, settings=Settings(enable_distributed_tracing=False))

        mock_instrument.assert_not_called()

    def test_enabled_without_otlp_endpoint_uses_console_exporter(self, monkeypatch):
        mock_instrument = MagicMock()
        monkeypatch.setattr(tracing_module.FastAPIInstrumentor, "instrument_app", mock_instrument)
        monkeypatch.setattr(tracing_module.trace, "set_tracer_provider", MagicMock())
        app = FastAPI()

        tracing_module.setup_tracing(
            app,
            settings=Settings(
                enable_distributed_tracing=True,
                otel_exporter_otlp_endpoint=None,
            ),
        )

        mock_instrument.assert_called_once()

    def test_enabled_with_otlp_endpoint_uses_otlp_exporter(self, monkeypatch):
        mock_instrument = MagicMock()
        mock_exporter_cls = MagicMock()
        monkeypatch.setattr(tracing_module.FastAPIInstrumentor, "instrument_app", mock_instrument)
        monkeypatch.setattr(tracing_module.trace, "set_tracer_provider", MagicMock())
        monkeypatch.setattr(tracing_module, "OTLPSpanExporter", mock_exporter_cls)
        app = FastAPI()

        tracing_module.setup_tracing(
            app,
            settings=Settings(
                enable_distributed_tracing=True,
                otel_exporter_otlp_endpoint="http://collector:4317",
            ),
        )

        mock_exporter_cls.assert_called_once_with(endpoint="http://collector:4317")
        mock_instrument.assert_called_once()


# ── P6.11 — Rate limiting middleware ─────────────────────────────────────────


class TestRateLimiting:
    def test_install_rate_limiting_sets_shared_limiter(self):
        from src.middleware.rate_limit import limiter as shared_limiter

        app = FastAPI()
        install_rate_limiting(app)

        assert app.state.limiter is shared_limiter

    def test_health_live_is_exempt_from_rate_limiting(self):
        app = FastAPI()
        install_rate_limiting(app)
        from src.routers.health import router as health_router

        app.include_router(health_router)
        client = TestClient(app)

        # Well beyond the default 5/second limit -- must all still succeed.
        for _ in range(15):
            response = client.get("/health/live")
            assert response.status_code == 200

    def test_real_app_health_live_is_exempt_despite_legacy_duplicate_route(self):
        """Regression test (live-verified bug, Session 21): the real app has
        a second, non-exempt `/health/live` route registered in main.py for
        P0-test backward compat. slowapi's `SlowAPIMiddleware` resolves
        exemption via `_find_route_handler`, which scans *every* matching
        route and keeps the LAST one -- not the first (which is what
        Starlette's own dispatcher actually serves). Since the legacy route
        is registered after health_router's exempt one, real traffic to
        `/health/live` was silently getting rate-limited in production
        despite the test above passing (that test's isolated app never
        registers the legacy duplicate, so it couldn't catch this). This
        must use the real `create_app()`, not an isolated app, or it will
        not reproduce the bug it guards against.
        """
        from src.main import create_app

        client = TestClient(create_app())

        for _ in range(15):
            response = client.get("/health/live")
            assert response.status_code == 200

    def test_unexempted_route_gets_throttled(self):
        """Uses an isolated Limiter/app (not the shared singleton) so this
        test can set an aggressively low limit without affecting any other
        test's view of the real, shared `limiter`."""
        from slowapi import Limiter, _rate_limit_exceeded_handler
        from slowapi.errors import RateLimitExceeded
        from slowapi.middleware import SlowAPIMiddleware
        from slowapi.util import get_remote_address

        test_limiter = Limiter(key_func=get_remote_address, default_limits=["2/minute"])
        app = FastAPI()
        app.state.limiter = test_limiter
        app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
        app.add_middleware(SlowAPIMiddleware)

        @app.get("/probe")
        async def probe() -> dict:
            return {"ok": True}

        client = TestClient(app)
        statuses = [client.get("/probe").status_code for _ in range(5)]

        assert 429 in statuses


# ── P6.12 — require_authenticated ────────────────────────────────────────────


class TestRequireAuthenticated:
    @pytest.mark.asyncio
    async def test_accepts_valid_jwt(self):
        token = create_access_token(user_id="user-1")
        creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

        result = await require_authenticated(credentials=creds, api_key=None)

        assert result == "user-1"

    @pytest.mark.asyncio
    async def test_accepts_valid_api_key(self):
        result = await require_authenticated(credentials=None, api_key=get_settings().api_key)

        assert result == "api-key"

    @pytest.mark.asyncio
    async def test_rejects_missing_credentials(self):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await require_authenticated(credentials=None, api_key=None)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_rejects_wrong_api_key(self):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await require_authenticated(credentials=None, api_key="wrong-key")

        assert exc_info.value.status_code == 401
