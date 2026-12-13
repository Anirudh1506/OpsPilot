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

from app import db  # noqa: E402
from app.observability import correlation_middleware, log_event, setup_logging  # noqa: E402
from app.simulator import api as simulator_api, store  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    with db.connect() as conn:
        store.ensure_schema(conn)
    yield


app = FastAPI(title="OpsPilot AI Service", version="0.1.0", lifespan=lifespan)
app.middleware("http")(correlation_middleware)
app.include_router(simulator_api.router)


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
