"""Observability extras — OpenTelemetry tracing + Sentry (P25).

All optional and gated by config; **no-op if disabled or the SDK isn't
installed**, so the zero-dep MVP runs untouched. Enable in production with
``pip install -r requirements-obs.txt`` + ``OTEL_ENABLED=true`` / ``SENTRY_DSN=...``.
Log aggregation (Loki) needs no app code — logs go to stdout and Promtail scrapes
them (see ops/promtail-config.yml + docker-compose obs profile).
"""
from __future__ import annotations

from app.config import settings
from app.core.logger import logger


def init_observability(app) -> None:
    _init_sentry()
    _init_tracing(app)


def _init_sentry() -> None:
    if not settings.sentry_dsn:
        return
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            environment=settings.sentry_environment,
        )
        logger.info("[obs] Sentry error reporting enabled")
    except Exception as e:  # SDK missing / bad DSN → degrade, never crash boot
        logger.warning(f"[obs] Sentry init skipped: {e}")


def _init_tracing(app) -> None:
    if not settings.otel_enabled:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
        )

        provider = TracerProvider(
            resource=Resource.create({"service.name": settings.otel_service_name})
        )
        if settings.otel_exporter_otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            sink = settings.otel_exporter_otlp_endpoint
        else:
            exporter = ConsoleSpanExporter()  # dev: spans to stdout, no collector
            sink = "console"
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
        logger.info(
            f"[obs] OTel tracing enabled (service={settings.otel_service_name}, sink={sink})"
        )
    except Exception as e:  # SDK missing → degrade, never crash boot
        logger.warning(f"[obs] OTel init skipped (pip install -r requirements-obs.txt?): {e}")
