from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.router import router as agents_router
from app.core.config import get_settings
from app.core.connections import check_dependencies
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.security import register_security_middleware
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.automation.router import router as automation_router
from app.modules.billing.router import router as billing_router
from app.modules.hotels.router import router as hotels_router
from app.modules.inventory.router import router as inventory_router
from app.modules.operations.router import router as operations_router
from app.modules.orders.router import router as orders_router
from app.modules.realtime.router import router as realtime_router
from app.modules.reservations.router import router as reservations_router
from app.modules.stays.router import router as stays_router
from app.rag.router import router as rag_router

_settings = get_settings()
configure_logging(_settings.log_level)

app = FastAPI(title="StayOS API")
register_security_middleware(app)
register_error_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.effective_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-CSRF-Token",
        "X-Request-ID",
        "X-Razorpay-Signature",
        "X-Razorpay-Event-Id",
    ],
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Shallow liveness check endpoint."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["system"])
def readiness() -> JSONResponse:
    """Readiness check verifying Postgres (+ pgvector/btree_gist) and Redis connectivity."""
    settings = get_settings()
    dep = check_dependencies(
        settings.normalized_database_url,
        settings.normalized_redis_url,
    )
    payload: dict[str, object] = {
        "status": "ready" if dep.ready else "not_ready",
        "postgres": "ok" if dep.postgres_ok else dep.postgres_error or "error",
        "extensions": dep.extensions,
        "missing_extensions": dep.missing_extensions,
        "redis": "ok" if dep.redis_ok else dep.redis_error or "error",
    }
    code = (
        status.HTTP_200_OK if dep.ready else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(status_code=code, content=payload)


app.include_router(auth_router, prefix="/api/v1")
app.include_router(hotels_router, prefix="/api/v1")
app.include_router(reservations_router, prefix="/api/v1")
app.include_router(stays_router, prefix="/api/v1")
app.include_router(orders_router, prefix="/api/v1")
app.include_router(operations_router, prefix="/api/v1")
app.include_router(realtime_router, prefix="/api/v1")
app.include_router(automation_router, prefix="/api/v1")
app.include_router(billing_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
app.include_router(rag_router, prefix="/api/v1")
app.include_router(agents_router, prefix="/api/v1")
