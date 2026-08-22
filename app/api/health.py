import time
from fastapi import APIRouter, Response, status
from sqlalchemy import text
from app.core.config import settings
from app.core.logging import logger
from app.db.database import get_db_session, get_pool_status
from app.services.analyzer_client import analyzer_client

router = APIRouter(tags=["Health"])

@router.get("/health")
async def health_check(response: Response):
    start = time.perf_counter()
    health_status = {
        "status": "healthy",
        "service": settings.APP_NAME,
        "mode": settings.IMPLEMENTATION_MODE,
        "dependencies": {},
        "db_pool": get_pool_status()
    }

    # 1. Check PostgreSQL Database Connectivity
    try:
        db_start = time.perf_counter()
        async with get_db_session() as session:
            await session.execute(text("SELECT 1"))
        db_latency_ms = round((time.perf_counter() - db_start) * 1000.0, 2)
        health_status["dependencies"]["database"] = {
            "status": "healthy",
            "latency_ms": db_latency_ms
        }
    except Exception as exc:
        health_status["status"] = "degraded"
        health_status["dependencies"]["database"] = {
            "status": "unhealthy",
            "error": str(exc)
        }

    # 2. Check Downstream Mock AI Analyzer Connectivity
    try:
        analyzer_res = await analyzer_client.check_health()
        health_status["dependencies"]["analyzer"] = analyzer_res
        if analyzer_res.get("status") != "reachable":
            health_status["status"] = "degraded"
    except Exception as exc:
        health_status["status"] = "degraded"
        health_status["dependencies"]["analyzer"] = {
            "status": "unreachable",
            "error": str(exc)
        }

    total_latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
    health_status["check_latency_ms"] = total_latency_ms

    if health_status["status"] != "healthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return health_status
