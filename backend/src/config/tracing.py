"""src/config/tracing.py

Purpose: Opt-in OpenTelemetry distributed tracing (PRD F-4.7), gated by
         ``settings.enable_distributed_tracing`` (default False — tracing
         has real overhead and most local/dev runs don't need it).
         Instruments the FastAPI app so every HTTP request becomes a span.
         Exports to a real OTLP collector if
         ``settings.otel_exporter_otlp_endpoint`` is set, otherwise falls
         back to a console exporter so tracing is still usable for local
         dev without standing up Jaeger/Tempo/etc.
PRD: F-4.7
Phase: P6.9
"""

from __future__ import annotations

import structlog
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from src.config.settings import Settings, get_settings

logger = structlog.get_logger()


def setup_tracing(app: FastAPI, settings: Settings | None = None) -> None:
    """Instrument *app* for distributed tracing, if enabled.

    No-op when ``settings.enable_distributed_tracing`` is False — the
    default for every environment until an operator explicitly opts in.

    Args:
        app:      The FastAPI application to instrument.
        settings: Explicit settings override (tests inject a
                  ``Settings(enable_distributed_tracing=True)`` instance
                  here rather than mutating the process-wide cached
                  singleton from :func:`get_settings`).
    """
    settings = settings or get_settings()
    if not settings.enable_distributed_tracing:
        logger.debug("tracing_disabled")
        return

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: settings.otel_service_name}))

    if settings.otel_exporter_otlp_endpoint:
        exporter: ConsoleSpanExporter | OTLPSpanExporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint
        )
        logger.info(
            "tracing_enabled", exporter="otlp", endpoint=settings.otel_exporter_otlp_endpoint
        )
    else:
        exporter = ConsoleSpanExporter()
        logger.info("tracing_enabled", exporter="console")

    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
