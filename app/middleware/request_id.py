import time
import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from app.core.logging import request_id_ctx, logger
from app.core.metrics import HTTP_REQUESTS_TOTAL, HTTP_REQUEST_DURATION_SECONDS

class RequestIdAndMetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        # Extract X-Request-ID header or generate a new UUID4
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(request_id)

        start_time = time.perf_counter()
        endpoint = request.url.path
        method = request.method

        # Log request start event (skip for prometheus scrape to keep logs clean)
        if endpoint not in ("/metrics", "/health"):
            logger.info(
                f"Started {method} {endpoint}",
                extra={
                    "event": "request_started",
                    "endpoint": endpoint,
                    "request_id": request_id,
                    "method": method
                }
            )

        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception as exc:
            logger.error(
                f"Unhandled exception processing {method} {endpoint}: {str(exc)}",
                exc_info=True,
                extra={
                    "event": "request_failed",
                    "endpoint": endpoint,
                    "request_id": request_id,
                    "error_type": exc.__class__.__name__
                }
            )
            raise
        finally:
            elapsed_sec = time.perf_counter() - start_time
            elapsed_ms = round(elapsed_sec * 1000.0, 2)

            # Record Prometheus metrics
            HTTP_REQUESTS_TOTAL.labels(
                method=method,
                endpoint=endpoint,
                status_code=str(status_code)
            ).inc()

            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                endpoint=endpoint
            ).observe(elapsed_sec)

            if endpoint not in ("/metrics", "/health"):
                logger.info(
                    f"Completed {method} {endpoint} - Status {status_code} in {elapsed_ms}ms",
                    extra={
                        "event": "request_completed",
                        "endpoint": endpoint,
                        "status_code": status_code,
                        "duration_ms": elapsed_ms,
                        "request_id": request_id
                    }
                )

            request_id_ctx.reset(token)
