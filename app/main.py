from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from app.core.config import settings
from app.core.logging import setup_logging, logger, request_id_ctx
from app.middleware.request_id import RequestIdAndMetricsMiddleware
from app.db.database import init_db, dispose_engine
from app.services.analyzer_client import analyzer_client
from app.api.routes import router as analysis_router
from app.api.health import router as health_router

# Initialize Structured JSON Logging
setup_logging(settings.LOG_LEVEL)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup actions
    logger.info(
        f"Starting {settings.APP_NAME} in [{settings.IMPLEMENTATION_MODE.upper()}] mode",
        extra={
            "event": "app_startup",
            "mode": settings.IMPLEMENTATION_MODE,
            "db_pool_size": settings.DB_POOL_SIZE,
            "db_pool_timeout": settings.DB_POOL_TIMEOUT,
            "analyzer_url": settings.ANALYZER_URL
        }
    )
    # Initialize database tables
    try:
        await init_db()
    except Exception as exc:
        logger.error(f"Failed to initialize database tables: {str(exc)}", exc_info=True)

    # Warm up HTTP client
    await analyzer_client.start()

    yield

    # Shutdown actions
    logger.info("Shutting down application and releasing resources", extra={"event": "app_shutdown"})
    await analyzer_client.close()
    await dispose_engine()

app = FastAPI(
    title=settings.APP_NAME,
    description="Opportunity Analysis Service with Observability & Database Contention Simulation",
    version="1.0.0",
    lifespan=lifespan
)

# Attach Middlewares
app.add_middleware(RequestIdAndMetricsMiddleware)

# Expose Prometheus Metrics Endpoint
@app.get("/metrics", tags=["Observability"], include_in_schema=False)
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

# Include API Routers
app.include_router(health_router)
app.include_router(analysis_router)

# Global Exception Handler for uniform error responses
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    req_id = request_id_ctx.get() or request.headers.get("X-Request-ID")
    logger.error(
        f"Unhandled server error on {request.url.path}: {str(exc)}",
        exc_info=True,
        extra={
            "event": "server_error",
            "request_id": req_id,
            "endpoint": request.url.path,
            "error_type": exc.__class__.__name__
        }
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal Server Error",
            "message": str(exc),
            "request_id": req_id,
            "mode": settings.IMPLEMENTATION_MODE
        },
        headers={"X-Request-ID": req_id} if req_id else {}
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
