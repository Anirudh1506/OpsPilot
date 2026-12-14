import hmac
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from dotenv import load_dotenv

# Local dev only (Compose injects env in Docker). Explicit path: the default search walks up to the repo-root
# .env, which holds the Docker secrets and would desync the internal token from a locally run Spring Boot.
# Must run before app modules read the environment.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exception_handlers import request_validation_exception_handler  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402

from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from app import db, migrate, rag  # noqa: E402
from app.investigation import api as investigation_api, runner  # noqa: E402
from app.mcp_server import mcp  # noqa: E402
from app.security import INTERNAL_API_TOKEN  # noqa: E402
from app.observability import correlation_middleware, log_event, setup_logging  # noqa: E402
from app.simulator import api as simulator_api  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    with db.connect() as conn:
        applied = migrate.migrate(conn)
    log_event("migrations_applied", applied=applied)
    rag.ingest()
    runner.init()
    runner.recover()
    global _mcp_app
    # A session manager runs once, so each app start builds a fresh MCP app (matters when tests restart the app).
    # DNS-rebinding protection is for browser-reachable servers; this one is internal and token-authenticated.
    _mcp_app = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True,
                                       transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    async with mcp.session_manager.run():
        yield


_mcp_app = None


async def mcp_with_token(scope, receive, send):
    if scope["type"] == "http":
        token = dict(scope["headers"]).get(b"x-internal-token", b"")
        if not hmac.compare_digest(token, INTERNAL_API_TOKEN.encode()):
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"detail":"invalid internal token"}'})
            return
    await _mcp_app(scope, receive, send)


app = FastAPI(title="OpsPilot AI Service", version="0.1.0", lifespan=lifespan)
app.middleware("http")(correlation_middleware)
app.include_router(simulator_api.router)
app.include_router(investigation_api.router)
app.mount("/mcp", mcp_with_token)


@app.exception_handler(RequestValidationError)
async def log_validation_error(request: Request, exc: RequestValidationError):
    # Log where and why validation failed, never the submitted values.
    log_event("validation_error", path=request.url.path, errors=[{"loc": e["loc"], "type": e["type"]} for e in exc.errors()])
    return await request_validation_exception_handler(request, exc)


def database_status() -> str:
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
        return "UP"
    except psycopg.Error:
        return "DOWN"


@app.get("/health")
def health() -> dict[str, str]:
    status = database_status()
    # The service itself is up if it answers; status reflects whether it can do real work.
    return {"service": "ai-service", "status": "UP" if status == "UP" else "DEGRADED", "database": status}
