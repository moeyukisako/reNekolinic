from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.endpoints.prescriptions import router as prescriptions_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.patients import router as patients_router
from app.api.v1.endpoints.payments import router as payments_router
from app.api.v1.endpoints.purchases import router as purchases_router
from app.api.v1.endpoints.users import router as users_router
from app.api.v1.endpoints.inventory import router as inventory_router
from app.api.errors import domain_error_handler, unhandled_error_handler, validation_error_handler
from app.domain.exceptions import DomainError
from app.shared.ids import uuid7


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied = request.headers.get("X-Request-Id")
        try:
            request.state.request_id = UUID(supplied) if supplied else uuid7()
        except ValueError:
            request.state.request_id = uuid7()
        response = await call_next(request)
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
app.include_router(purchases_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}