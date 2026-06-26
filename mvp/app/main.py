import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.api import audit, auth, batch, chat, dashboard, feedback, files, ocr, prescriptions, regulation, reports, ws
from app.config import settings
from app.core.logger import logger, setup_logging
from app.core.metrics import metrics_payload, record_http
from app.services.events import (
    WebSocketHub,
    feed,
    make_event_bus,
    register_default_subscribers,
)
from app.services.knows.factory import make_knows_client
from app.services.storage.store import init_store, shutdown_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("医审星云启动中…")

    # storage backend (json | postgres) — fails fast at startup if misconfigured
    await init_store()

    # external evidence client
    knows = make_knows_client()
    app.state.knows = knows

    # event bus (memory | redis) + default async subscribers
    bus = make_event_bus()
    register_default_subscribers(bus)
    # WebSocket fan-out hub: bridges events → live态势看板 clients
    hub = WebSocketHub()
    hub.register(bus)
    app.state.ws_hub = hub

    # P3 监管飞轮: index each audit + label on feedback (needs postgres + pgvector)
    app.state.flywheel = None
    if settings.rag_enabled and (settings.store_backend or "").lower() == "postgres":
        from app.services.knowledge.flywheel import Flywheel
        from app.services.knowledge.vector_store import ensure_schema

        await ensure_schema()
        flywheel = Flywheel()
        flywheel.register(bus)
        app.state.flywheel = flywheel
        logger.info("[flywheel] RAG semantic index enabled")

    await bus.start()
    app.state.event_bus = bus
    app.state.feed = feed

    try:
        yield
    finally:
        logger.info("医审星云关闭中…")
        await bus.aclose()
        await knows.aclose()
        await shutdown_store()


app = FastAPI(
    title="医审星云 EvidenceLens",
    version="1.0.0",
    description="医保用药合规智能稽核 Agent",
    lifespan=lifespan,
)

# Rate limiting (P2/P21): per-client-IP token bucket, protects the API + downstream.
# storage_uri=redis → counts shared across API replicas (P21 多副本一致); else in-process.
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{settings.rate_limit_per_minute}/minute"],
    enabled=settings.rate_limit_enabled,
    storage_uri=(settings.redis_url if settings.rate_limit_redis else "memory://"),
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# Observability (P25): OTel tracing + Sentry — no-op unless enabled + SDK installed.
from app.core.observability import init_observability  # noqa: E402

init_observability(app)


@app.middleware("http")
async def _metrics_middleware(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    record_http(request.method, response.status_code, time.perf_counter() - start)
    return response


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus scrape endpoint (open, unauthenticated)."""
    body, content_type = metrics_payload()
    return Response(content=body, media_type=content_type)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(prescriptions.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(ocr.router, prefix="/api/v1")
app.include_router(batch.router, prefix="/api/v1")
app.include_router(feedback.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(regulation.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(ws.router, prefix="/api/v1")
app.include_router(files.router, prefix="/api/v1")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "evidence-lens"}


@app.get("/api/v1/agents")
async def list_agents_endpoint():
    """The four functional agents (架构 §2.1④ / P9 registry)."""
    from app.services.agent.registry import list_agents

    return {"agents": list_agents()}
