import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, Optional

# Context variable to track the active request ID across async coroutines
request_id_ctx: ContextVar[Optional[str]] = ContextVar("request_id", default=None)

class StructuredJsonFormatter(logging.Formatter):
    """
    Formats logs as single-line JSON objects with ISO 8601 timestamps,
    log level, request ID, event names, and arbitrary extra fields.
    """
    def format(self, record: logging.LogRecord) -> str:
        log_data: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Include request_id if available in context or record
        req_id = getattr(record, "request_id", None) or request_id_ctx.get()
        if req_id:
            log_data["request_id"] = req_id

        # Include custom event and extra fields passed via extra={}
        if hasattr(record, "event"):
            log_data["event"] = record.event
        if hasattr(record, "duration_ms"):
            log_data["duration_ms"] = record.duration_ms
        if hasattr(record, "endpoint"):
            log_data["endpoint"] = record.endpoint
        if hasattr(record, "status_code"):
            log_data["status_code"] = record.status_code
        if hasattr(record, "error_type"):
            log_data["error_type"] = record.error_type
        if hasattr(record, "extra_data"):
            log_data.update(record.extra_data)

        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data)

def setup_logging(log_level: str = "INFO") -> logging.Logger:
    """Configures root and app loggers to output structured JSON to stdout."""
    logger = logging.getLogger()
    logger.setLevel(log_level.upper())

    # Clear existing handlers to prevent duplicate output
    logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StructuredJsonFormatter())
    logger.addHandler(handler)

    # Suppress excessive logging from noisy third-party libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    return logging.getLogger("app")

logger = logging.getLogger("app")
