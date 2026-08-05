import logging
import time
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.endpoints.prescriptions import router as prescriptions_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.patients import router as patients_router
from app.api.v1.endpoints.payments import payment_orders_router, router as payments_router
from app.api.v1.endpoints.purchases import router as purchases_router
from app.api.v1.endpoints.users import router as users_router
from app.api.v1.endpoints.inventory import router as inventory_router
from app.api.v1.endpoints.operations import router as operations_router
from app.api.errors import domain_error_handler, unhandled_error_handler, validation_error_handler
from app.domain.exceptions import DomainError
from app.shared.ids import uuid7
from app.shared.logging import configure_logging
from app.infrastructure.database.session import get_engine

logger = logging.getLogger(__name__)
configure_logging()


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        supplied = request.headers.get("X-Request-Id")
        try:
            request.state.request_id = UUID(supplied) if supplied else uuid7()
        except ValueError:
            request.state.request_id = uuid7()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        level = logging.WARNING if response.status_code >= 400 else logging.INFO
        logger.log(level, "request completed", extra={"event_type": "request", "request_id": str(request.state.request_id), "method": request.method, "path": request.url.path, "status_code": response.status_code, "duration_ms": duration_ms})
        response.headers["X-Request-Id"] = str(request.state.request_id)
        return response


app = FastAPI(title="Nekolinic API", version="0.1.0")
app.add_middleware(RequestContextMiddleware)
app.add_exception_handler(DomainError, domain_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)
app.include_router(prescriptions_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(patients_router, prefix="/api/v1")
app.include_router(payments_router, prefix="/api/v1")
app.include_router(payment_orders_router, prefix="/api/v1")
app.include_router(purchases_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(operations_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    logger.info("health check succeeded", extra={"event_type": "health"})
    return {"status": "ok"}


@app.get("/health/database", tags=["system"])
def database_health_check() -> dict[str, str]:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("database health check failed", extra={"event_type": "health", "health_status": "error"})
        return JSONResponse(status_code=503, content={"status": "error", "database": "unavailable"})
    logger.info("database health check succeeded", extra={"event_type": "health"})
    return {"status": "ok", "database": "ok"}
