import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.db.connection import close_db, init_schema, open_db
from app.exceptions import AppError
from app.logging_config import configure_logging
from app.routers import health, monitors, status
from app.seed import load_seed_file
from app.services.scheduler import start_scheduler, stop_scheduler
from app.settings import get_settings

logger = logging.getLogger("app.main")
access_logger = logging.getLogger("app.access")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_file)
    logger.info(
        "service_starting database=%s tick_s=%d default_interval_s=%d default_timeout_s=%d "
        "default_threshold=%d seed_file=%s log_file=%s",
        settings.database_path,
        settings.coordinator_tick_seconds,
        settings.default_check_interval_seconds,
        settings.default_timeout_seconds,
        settings.default_failure_threshold,
        settings.seed_file,
        settings.log_file,
    )
    conn = await open_db(settings.database_path)
    await init_schema(conn)
    if settings.seed_file:
        await load_seed_file(conn, settings.seed_file, settings)
    app.state.db = conn
    app.state.http_client = httpx.AsyncClient()
    scheduler_task = await start_scheduler(conn, app.state.http_client, settings)
    app.state.scheduler_task = scheduler_task
    logger.info("service_started")
    yield
    logger.info("service_stopping")
    await stop_scheduler(scheduler_task)
    await app.state.http_client.aclose()
    await close_db(conn)
    logger.info("service_stopped")


def create_app() -> FastAPI:
    app = FastAPI(title="URL Monitor API", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(monitors.router)
    app.include_router(status.router)

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = int((time.perf_counter() - start) * 1000)
            access_logger.exception(
                "request_failed method=%s path=%s duration_ms=%d request_id=%s",
                request.method,
                request.url.path,
                duration_ms,
                req_id,
            )
            raise
        duration_ms = int((time.perf_counter() - start) * 1000)
        level = logging.WARNING if response.status_code >= 500 else logging.INFO
        access_logger.log(
            level,
            "request method=%s path=%s query=%r status=%d duration_ms=%d request_id=%s",
            request.method,
            request.url.path,
            request.url.query,
            response.status_code,
            duration_ms,
            request_id,
        )
        response.headers["x-request-id"] = request_id
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request, exc: AppError):
        return JSONResponse(
            status_code=exc.status,
            content={"error": exc.code, "message": exc.message},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, exc: RequestValidationError):
        messages = "; ".join(
            f"{'.'.join(str(loc) for loc in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        logger.info("validation_error path=%s detail=%r", request.url.path, messages)
        return JSONResponse(
            status_code=422,
            content={"error": "VALIDATION_ERROR", "message": messages},
        )

    return app


app = create_app()
