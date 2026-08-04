import logging
from typing import Any
from uuid import UUID

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.exceptions import DomainError
from app.shared.ids import uuid7

logger = logging.getLogger(__name__)


def request_id_for(request: Request) -> UUID:
    return getattr(request.state, "request_id", uuid7())


def error_response(request: Request, code: str, message: str, status_code: int, details: dict[str, Any] | None = None) -> JSONResponse:
    request_id = request_id_for(request)
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or {}, "request_id": str(request_id)}},
        headers={"X-Request-Id": str(request_id)},
    )


async def domain_error_handler(request: Request, error: DomainError) -> JSONResponse:
    return error_response(request, error.code, error.message, error.http_status, error.details)


async def validation_error_handler(request: Request, error: RequestValidationError) -> JSONResponse:
    return error_response(request, "VALIDATION_ERROR", "Request validation failed.", 422, {"errors": error.errors()})


async def unhandled_error_handler(request: Request, error: Exception) -> JSONResponse:
    logger.exception("Unhandled request error", extra={"request_id": str(request_id_for(request)), "operation": request.url.path, "error_code": "INTERNAL_ERROR"})
    return error_response(request, "INTERNAL_ERROR", "Internal server error.", 500)