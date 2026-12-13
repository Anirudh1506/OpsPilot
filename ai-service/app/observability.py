import json
import logging
import time
import uuid
from contextvars import ContextVar

from fastapi import Request

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="-")
log = logging.getLogger("opspilot")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")


def log_event(event: str, **fields: object) -> None:
    """One JSON object per line, always carrying the correlation id."""
    log.info(json.dumps({"event": event, "correlation_id": correlation_id.get(), **fields}, default=str))


async def correlation_middleware(request: Request, call_next):
    cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
    correlation_id.set(cid)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = cid
    log_event("http_request", method=request.method, path=request.url.path, status=response.status_code,
              duration_ms=round((time.perf_counter() - started) * 1000, 1))
    return response
