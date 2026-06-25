from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import audit, batch, chat, dashboard, feedback, ocr, prescriptions, regulation, reports
from app.core.logger import logger, setup_logging
from app.services.knows.factory import make_knows_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("循证哨兵启动中…")
    knows = make_knows_client()
    app.state.knows = knows
    try:
        yield
    finally:
        logger.info("循证哨兵关闭中…")
        await knows.aclose()


app = FastAPI(
    title="循证哨兵 EvidenceSentinel",
    version="1.0.0",
    description="医保用药合规智能稽核 Agent",
    lifespan=lifespan,
)

app.include_router(audit.router, prefix="/api/v1")
app.include_router(prescriptions.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(ocr.router, prefix="/api/v1")
app.include_router(batch.router, prefix="/api/v1")
app.include_router(feedback.router, prefix="/api/v1")
app.include_router(dashboard.router, prefix="/api/v1")
app.include_router(regulation.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "evidence-sentinel"}
