"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException

from app.api import (
    ai,
    assessments,
    audit,
    auth,
    dashboard,
    datasets,
    duplicates,
    health,
    imports,
    issues,
    mappings,
    profiles,
    readiness,
    reports,
    rules,
    users,
)
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError
from app.core.middleware import RequestMiddleware
from app.schemas.common import ErrorResponse
from app.services.demo_users import ensure_no_demo_users

log = logging.getLogger("app")

API_PREFIX = "/api/v1"
MAX_JSON_BYTES = 1024 * 1024
API_MODULES = (
    auth,
    users,
    datasets,
    imports,
    rules,
    profiles,
    assessments,
    issues,
    duplicates,
    readiness,
    dashboard,
    mappings,
    reports,
    ai,
    audit,
)


def _error(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = {"code": code, "message": message, "details": details, "request_id": request_id}
    return JSONResponse({"error": jsonable_encoder(body)}, status_code=status)


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.environment == "production":
        with session_scope() as session:
            ensure_no_demo_users(session, settings)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    docs = settings.environment != "production"
    app = FastAPI(
        title="SAP Master Data Guardian API",
        version="0.1.0",
        description="Independent portfolio project. Not affiliated with or certified by SAP.",
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=_lifespan,
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    app.add_middleware(
        RequestMiddleware,
        max_body_bytes=MAX_JSON_BYTES,
        upload_path=f"{API_PREFIX}/imports",
        max_upload_bytes=settings.max_upload_bytes * settings.max_upload_files + 1024 * 1024,
    )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message_de, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Echo the location and reason only, never the submitted values.
        details = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return _error(request, 422, "validation_failed", "Die Eingaben sind ungültig.", details)

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, exc: HTTPException) -> JSONResponse:
        messages = {404: "Die Ressource wurde nicht gefunden.", 405: "Methode nicht erlaubt."}
        message = messages.get(exc.status_code, "Die Anfrage konnte nicht verarbeitet werden.")
        return _error(request, exc.status_code, f"http_{exc.status_code}", message)

    @app.exception_handler(DataError)
    async def handle_data_error(request: Request, exc: DataError) -> JSONResponse:
        # Values PostgreSQL cannot store, e.g. NUL characters in free text.
        return _error(request, 422, "validation_failed", "Die Eingaben sind ungültig.")

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error: %s", type(exc).__name__, exc_info=exc)
        return _error(request, 500, "internal_error", "Interner Fehler. Bitte später erneut versuchen.")

    app.include_router(health.router)
    for module in API_MODULES:
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
