"""ChatDoc 2.1 FastAPI application entry point.

Run locally from the project root (with Docker Qdrant running on port 6333):
    .\\.venv\\Scripts\\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.router import api_router
from backend.app.core.config import Settings, get_settings
from backend.app.core.container import AppContainer
from backend.app.core.exceptions import ChatDocError
from backend.app.core.logging import configure_logging, request_id_var
from backend.app.core.security_logging import configure_security_logging
from backend.app.core.rate_limit import RateLimitMiddleware, build_rate_limit_state
from backend.app.core.request_size_limit import (
    RequestSizeLimitMiddleware,
    build_request_size_policy,
)

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, container: AppContainer | None = None) -> FastAPI:
    """App factory supporting clean test injection of custom Settings or AppContainer."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    configure_security_logging(cfg.security_log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        owns_container = container is None
        app.state.container = container or AppContainer(cfg)
        logger.info(
            "%s started (env=%s, rate_limit_enabled=%s, general=%d/%ds, chat=%d/%ds, upload=%d/%ds, "
            "trusted_proxies=%d, request_size_limit_enabled=%s).",
            cfg.app_name,
            cfg.app_env,
            cfg.rate_limit_enabled,
            cfg.rate_limit_general,
            cfg.rate_limit_window_seconds,
            cfg.rate_limit_chat,
            cfg.rate_limit_window_seconds,
            cfg.rate_limit_upload,
            cfg.rate_limit_window_seconds,
            len(trusted_proxies),
            cfg.request_size_limit_enabled,
        )
        if (
            cfg.request_size_limit_enabled
            and cfg.request_size_limit_upload_mb < cfg.max_upload_size_mb
        ):
            logger.warning(
                "REQUEST_SIZE_LIMIT_UPLOAD_MB (%d) is smaller than MAX_UPLOAD_SIZE_MB (%d); "
                "uploads approaching the file limit will be rejected with HTTP 413 by middleware.",
                cfg.request_size_limit_upload_mb,
                cfg.max_upload_size_mb,
            )
        try:
            yield
        finally:
            if owns_container:
                app.state.container.close()
                logger.info("%s shutdown complete; stores closed.", cfg.app_name)

    app = FastAPI(
        title=cfg.app_name,
        version="2.1.0",
        description="Local AI-powered RAG Knowledge Assistant with citations, refusal, and conflict detection.",
        lifespan=lifespan,
    )

    rate_limiter, trusted_proxies = build_rate_limit_state(cfg)
    app.state.rate_limiter = rate_limiter

    size_policy = build_request_size_policy(cfg)

    # Middleware execution order (last registered runs outermost):
    #   CORSMiddleware -> RateLimitMiddleware -> RequestSizeLimitMiddleware -> FastAPI
    #
    # - CORSMiddleware stays outermost so OPTIONS preflight passes and 413/429 carry CORS headers.
    # - RateLimitMiddleware reads only headers/IP (zero body buffering) and throttles floods even
    #   if a client sends repeated oversized requests.
    # - RequestSizeLimitMiddleware enforces Content-Length and streaming byte limits before
    #   FastAPI parses multipart/JSON bodies or invokes expensive ingestion/LLM operations.
    app.add_middleware(
        RequestSizeLimitMiddleware,
        policy=size_policy,
        enabled=cfg.request_size_limit_enabled,
    )

    app.add_middleware(
        RateLimitMiddleware,
        limiter=rate_limiter,
        enabled=cfg.rate_limit_enabled,
        trusted_proxies=trusted_proxies,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
        ],
    )

    @app.exception_handler(ChatDocError)
    async def handle_chatdoc_error(_: Request, exc: ChatDocError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": request_id_var.get(),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "details": {"errors": exc.errors()},
                    "request_id": request_id_var.get(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected server error occurred.",
                    "details": {},
                    "request_id": request_id_var.get(),
                }
            },
        )

    app.include_router(api_router)
    return app


app = create_app()
