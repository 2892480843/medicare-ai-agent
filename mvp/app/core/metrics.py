"""Prometheus metrics (P8 — Observability).

Optional dependency: if prometheus_client isn't installed, every recorder is a
no-op and /metrics returns a notice, so the MVP still runs with zero extra deps.
"""
from __future__ import annotations

try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        Counter,
        Gauge,
        Histogram,
        generate_latest,
    )

    _ENABLED = True
except Exception:  # pragma: no cover - prometheus_client not installed
    _ENABLED = False
    CONTENT_TYPE_LATEST = "text/plain"


if _ENABLED:
    HTTP_REQUESTS = Counter(
        "el_http_requests_total", "HTTP requests", ["method", "status"]
    )
    HTTP_LATENCY = Histogram(
        "el_http_request_duration_seconds", "HTTP request latency", ["method"]
    )
    AUDITS = Counter("el_audits_total", "Audits performed", ["engine"])
    AUDIT_VIOLATIONS = Counter("el_audit_violations_total", "Violations found")
    EVENTS = Counter("el_events_published_total", "Domain events", ["event_type"])
    BREAKER_STATE = Gauge(
        "el_circuit_breaker_state", "0=closed 0.5=half_open 1=open", ["name"]
    )


def record_http(method: str, status: int, elapsed: float) -> None:
    if not _ENABLED:
        return
    HTTP_REQUESTS.labels(method=method, status=str(status)).inc()
    HTTP_LATENCY.labels(method=method).observe(elapsed)


def record_audit(engine: str, violations: int) -> None:
    if not _ENABLED:
        return
    AUDITS.labels(engine=engine or "unknown").inc()
    if violations:
        AUDIT_VIOLATIONS.inc(violations)


def record_event(event_type: str) -> None:
    if not _ENABLED:
        return
    EVENTS.labels(event_type=event_type).inc()


def _refresh_breakers() -> None:
    if not _ENABLED:
        return
    from app.core.resilience import knows_breaker, llm_breaker

    mapping = {"closed": 0.0, "half_open": 0.5, "open": 1.0}
    for b in (llm_breaker, knows_breaker):
        BREAKER_STATE.labels(name=b.name).set(mapping.get(b.state, 0.0))


def metrics_payload() -> tuple[bytes, str]:
    """Return (body, content_type) for the /metrics endpoint."""
    if not _ENABLED:
        return (
            b"# prometheus_client not installed; metrics disabled\n",
            "text/plain",
        )
    _refresh_breakers()  # sample gauge state at scrape time
    return generate_latest(), CONTENT_TYPE_LATEST
