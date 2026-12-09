"""FastAPI entry point for the Privy backend."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# Load .env before importing modules that read configuration at import time.
load_dotenv()

from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import mapping_store as store
from .logging_utils import (
    LOG_FILE_PATH,
    log_event,
    new_request_id,
    reset_request_id,
    set_request_id,
)
from .routers import chats, upload, messages, admin, auth

logger = logging.getLogger("app.main")

RUNTIME_ENVIRONMENT = os.getenv("PRIVY_ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = RUNTIME_ENVIRONMENT in {"production", "prod"}


def _csv_env(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


ALLOWED_ORIGINS = _csv_env(
    "ALLOWED_ORIGINS", "" if IS_PRODUCTION else "http://localhost:5173"
)
ALLOWED_HOSTS = _csv_env(
    "ALLOWED_HOSTS",
    "*" if not IS_PRODUCTION else ("*.run.app" if os.getenv("K_SERVICE") else ""),
)

if "*" in ALLOWED_ORIGINS:
    raise RuntimeError(
        "ALLOWED_ORIGINS must contain explicit origins when credentials are enabled."
    )

if IS_PRODUCTION and not ALLOWED_HOSTS:
    raise RuntimeError("Set ALLOWED_HOSTS to the deployed API host(s) in production.")

MAX_REQUEST_BYTES = int(os.getenv("PRIVY_MAX_REQUEST_BYTES", str(30 * 1024 * 1024)))
ENABLE_API_DOCS = os.getenv(
    "PRIVY_ENABLE_API_DOCS",
    "false" if IS_PRODUCTION else "true",
).strip().lower() not in {"0", "false", "no", "off"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.init_db()
    logger.info("Privy API started environment=%s log_file=%s", RUNTIME_ENVIRONMENT, LOG_FILE_PATH)
    yield


app = FastAPI(
    title="Privy API",
    version="0.1.0",
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
    lifespan=lifespan,
)


class RequestBodyTooLarge(Exception):
    pass


class RequestBodyLimitMiddleware:
    """Count actual ASGI request bytes; Content-Length is only an early hint."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise RequestBodyTooLarge()
            return message

        async def tracked_send(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if not response_started:
                response = JSONResponse(status_code=413, content={"detail": "Request is too large."})
                await response(scope, receive, send)


app.add_middleware(RequestBodyLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)


@app.middleware("http")
async def request_id_and_size_middleware(request: Request, call_next):
    request_id = new_request_id()
    token = set_request_id(request_id)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        reset_request_id(token)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"

    if IS_PRODUCTION:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

    return response


if IS_PRODUCTION:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Guest-Session"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = request.headers.get("X-Request-ID") or "-"
    log_event(
        logger,
        "request_validation_failed",
        level=logging.WARNING,
        path=request.url.path,
        method=request.method,
        error_count=len(exc.errors()),
    )
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid request.", "request_id": request_id},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = request.headers.get("X-Request-ID") or "-"
    # Do not log str(exc): unexpected exceptions can contain provider responses,
    # file paths, SQL fragments, or request data.
    log_event(
        logger,
        "unhandled_exception",
        level=logging.ERROR,
        path=request.url.path,
        method=request.method,
        exception_type=type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An internal server error occurred.",
            "request_id": request_id,
        },
    )


@app.get("/api/health")
def health():
    try:
        store.init_db()
    except SQLAlchemyError:
        log_event(
            logger,
            "health_check_database_unavailable",
            level=logging.ERROR,
        )
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable"},
        )
    return {"status": "ok"}


app.include_router(chats.router)
app.include_router(upload.router)
app.include_router(messages.router)
app.include_router(admin.router)
app.include_router(auth.router)

# In Cloud Run, serve the Vite build from the same origin as the API. Local
# development keeps using the Vite dev server and its /api proxy.
FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend_dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
