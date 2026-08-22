import asyncio
import time
from typing import Dict, Any, Optional
import httpx
from app.core.config import settings
from app.core.logging import logger
from app.core.metrics import DOWNSTREAM_REQUEST_DURATION_SECONDS, DOWNSTREAM_REQUESTS_TOTAL

class AnalyzerClient:
    def __init__(self):
        self._client: Optional[httpx.AsyncClient] = None
        self._current_base_url: Optional[str] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    @property
    def base_url(self) -> str:
        return settings.ANALYZER_URL.rstrip("/")

    async def start(self):
        target_url = self.base_url
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        if (
            self._client is None
            or self._client.is_closed
            or self._current_base_url != target_url
            or self._loop != current_loop
        ):
            if self._client and not self._client.is_closed:
                try:
                    await self._client.aclose()
                except Exception:
                    pass
            self._client = httpx.AsyncClient(
                base_url=target_url,
                timeout=httpx.Timeout(settings.ANALYZER_TIMEOUT_SECONDS, connect=5.0),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50)
            )
            self._current_base_url = target_url
            self._loop = current_loop

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
            self._loop = None

    async def analyze(self, title: str, company: str, description: str, request_id: Optional[str] = None) -> Dict[str, Any]:
        await self.start()

        url = "/analyze"
        headers = {}
        if request_id:
            headers["X-Request-ID"] = request_id

        payload = {
            "title": title,
            "company": company,
            "description": description
        }

        start_time = time.perf_counter()
        logger.info(
            f"Calling Downstream Mock AI Analyzer for '{title}' at '{company}'",
            extra={"event": "downstream_call_started", "service": "mock-ai-analyzer", "request_id": request_id}
        )

        status = "error"
        try:
            response = await self._client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            status = "success"
            data = response.json()
            return data
        except httpx.HTTPStatusError as exc:
            status = f"http_{exc.response.status_code}"
            logger.error(
                f"Downstream analyzer returned error HTTP {exc.response.status_code}: {exc.response.text}",
                extra={"event": "downstream_call_failed", "status_code": exc.response.status_code, "request_id": request_id}
            )
            raise
        except httpx.RequestError as exc:
            status = "connection_error"
            logger.error(
                f"Downstream analyzer connection failed: {str(exc)}",
                extra={"event": "downstream_call_failed", "error": str(exc), "request_id": request_id}
            )
            raise
        finally:
            elapsed_sec = time.perf_counter() - start_time
            elapsed_ms = round(elapsed_sec * 1000.0, 2)
            DOWNSTREAM_REQUEST_DURATION_SECONDS.labels(service="mock-ai-analyzer", status=status).observe(elapsed_sec)
            DOWNSTREAM_REQUESTS_TOTAL.labels(service="mock-ai-analyzer", status=status).inc()

            logger.info(
                f"Downstream Mock AI Analyzer call completed ({status}) in {elapsed_ms}ms",
                extra={
                    "event": "downstream_call_completed",
                    "service": "mock-ai-analyzer",
                    "duration_ms": elapsed_ms,
                    "status": status,
                    "request_id": request_id
                }
            )

    async def check_health(self) -> Dict[str, Any]:
        await self.start()
        try:
            resp = await self._client.get("/health", timeout=3.0)
            if resp.status_code == 200:
                return {"status": "reachable", "details": resp.json()}
            return {"status": "unhealthy", "code": resp.status_code}
        except Exception as exc:
            return {"status": "unreachable", "error": str(exc)}

analyzer_client = AnalyzerClient()
