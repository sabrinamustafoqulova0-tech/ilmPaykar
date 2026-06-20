"""
Paykar ILM - Main FastAPI application.
"""

import logging
from contextlib import asynccontextmanager

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
from sentry_sdk.integrations.redis import RedisIntegration
from sentry_sdk.integrations.celery import CeleryIntegration

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from app.core.config import settings

# Initialize Sentry
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        traces_sample_rate=0.1 if settings.ENVIRONMENT == "production" else 1.0,
        profiles_sample_rate=0.1 if settings.ENVIRONMENT == "production" else 1.0,
        integrations=[
            FastApiIntegration(transaction_style="endpoint"),
            SqlalchemyIntegration(),
            RedisIntegration(),
            CeleryIntegration(),
        ],
        # Don't send PII
        send_default_pii=False,
        # Filter sensitive data
        before_send=lambda event, hint: _filter_sensitive_data(event),
    )


def _filter_sensitive_data(event):
    """Filter sensitive data before sending to Sentry."""
    # Remove sensitive headers
    if "request" in event and "headers" in event["request"]:
        headers = event["request"]["headers"]
        sensitive_headers = ["authorization", "cookie", "x-api-key"]
        for header in sensitive_headers:
            if header in headers:
                headers[header] = "[Filtered]"

    return event
from app.core.database import init_db, close_db, check_db_health
from app.core.redis import close_redis, check_redis_health
from app.core.middleware import (
    RequestIDMiddleware,
    RequestLoggingMiddleware,
    ErrorHandlingMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.api.v1.router import api_router
from app.schemas.common import HealthResponse, ServiceHealth

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    # Note: Tables are created via Alembic migrations
    yield
    # Shutdown
    logger.info("Shutting down...")
    await close_db()
    await close_redis()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Корпоративная платформа обучения Paykar ILM",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else "/api/openapi.json",
    lifespan=lifespan,
)

# CORS - restricted methods and headers for security
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Request-ID",
        "X-Requested-With",
        "Accept",
        "Accept-Language",
    ],
    expose_headers=["X-Request-ID", "X-Response-Time"],
)

# Custom middleware (order matters: first added = last executed)
# Security headers (outermost - runs first)
app.add_middleware(SecurityHeadersMiddleware)
# Rate limiting
app.add_middleware(RateLimitMiddleware, requests_per_minute=120, burst=20)
# Error handling
app.add_middleware(ErrorHandlingMiddleware)
# Request logging
app.add_middleware(RequestLoggingMiddleware)
# Request ID (innermost - runs last, but sets ID for others)
app.add_middleware(RequestIDMiddleware)


# Exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle validation errors."""
    errors = exc.errors()
    first_error = errors[0] if errors else {"msg": "Ошибка валидации"}
    field = ".".join(str(loc) for loc in first_error.get("loc", [])[1:])
    message = first_error.get("msg", "Ошибка валидации")

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": f"{field}: {message}" if field else message,
            "errors": [
                {
                    "field": ".".join(str(loc) for loc in e.get("loc", [])[1:]),
                    "message": e.get("msg")
                }
                for e in errors
            ]
        }
    )


# Health check
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint with real service checks."""
    from datetime import datetime, timezone

    # Check database
    db_healthy, db_latency, db_error = await check_db_health()
    db_status = ServiceHealth(
        status="healthy" if db_healthy else "unhealthy",
        latency_ms=db_latency,
        error=db_error
    )

    # Check Redis
    redis_healthy, redis_latency, redis_error = await check_redis_health()
    redis_status = ServiceHealth(
        status="healthy" if redis_healthy else "unhealthy",
        latency_ms=redis_latency,
        error=redis_error
    )

    # Overall status
    all_healthy = db_healthy and redis_healthy
    overall_status = "healthy" if all_healthy else "unhealthy"

    return HealthResponse(
        status=overall_status,
        version=settings.APP_VERSION,
        database=db_status,
        redis=redis_status,
        timestamp=datetime.now(timezone.utc).isoformat()
    )


# API routes
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


# Serve locally stored files (development fallback)
@app.get("/api/v1/files/{file_path:path}", include_in_schema=False)
async def serve_local_file(file_path: str):
    """Serve files from local storage (dev fallback when S3 not configured)."""
    from pathlib import Path
    from fastapi.responses import FileResponse

    local_dir = Path("/tmp/ilm-storage")
    full_path = (local_dir / file_path).resolve()

    if not str(full_path).startswith(str(local_dir.resolve())):
        return JSONResponse(status_code=403, content={"detail": "Access denied"})

    if not full_path.exists() or not full_path.is_file():
        return JSONResponse(status_code=404, content={"detail": "File not found"})

    return FileResponse(str(full_path))


# Root redirect
@app.get("/", include_in_schema=False)
async def root():
    return {"message": f"Welcome to {settings.APP_NAME}", "docs": "/docs"}
