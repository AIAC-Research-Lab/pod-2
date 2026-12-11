"""FastAPI application exposing the existing AI travel-planning backend."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.errors import ApiServiceError
from api.routers import destinations, home, stays, travel, trips
from backend import initialize_backend

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")
logger = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    initialize_backend()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Agentcase Travel Planner API",
        version="1.0.0",
        lifespan=lifespan,
    )
    origins = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ApiServiceError)
    async def handle_service_error(
        _: Request,
        exc: ApiServiceError,
    ) -> JSONResponse:
        if exc.status_code >= 500:
            logger.warning("API service failure (%s): %s", exc.code, exc)
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"][1:]),
                "message": error["msg"],
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "The request contains invalid values.",
                    "details": errors,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "http_error",
                    "message": str(exc.detail),
                }
            },
            headers=exc.headers,
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        try:
            initialize_backend()
        except Exception as exc:
            logger.exception("Database health check failed")
            raise ApiServiceError("database_unavailable", "SQLite is unavailable.", 503) from exc
        return {"status": "ok", "database": "ok"}

    for router in (
        home.router,
        destinations.router,
        trips.router,
        travel.router,
        stays.router,
    ):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
