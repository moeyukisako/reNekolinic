import logging
import time
import asyncio
import os
from contextlib import asynccontextmanager
from uuid import UUID
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.staticfiles import StaticFiles

from app.api.v1.endpoints.prescriptions import router as prescriptions_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.patients import router as patients_router
from app.api.v1.endpoints.payments import payment_orders_router, router as payments_router
from app.api.v1.endpoints.purchases import router as purchases_router
from app.api.v1.endpoints.users import router as users_router
from app.api.v1.endpoints.inventory import router as inventory_router
from app.api.v1.endpoints.operations import router as operations_router
from app.api.v1.endpoints.backgrounds import router as backgrounds_router
from app.api.errors import domain_error_handler, unhandled_error_handler, validation_error_handler
from app.domain.exceptions import DomainError
from app.shared.ids import uuid7
from app.shared.logging import configure_logging
from app.infrastructure.database.session import get_engine
from app.application.workflow_listener import listen_workflow_outbox
from app.api.v1.endpoints.workflow import router as workflow_router
from app.api.v1.endpoints.retail_orders import router as retail_orders_router
from app.api.v1.endpoints.icd_codes import router as icd_codes_router
from app.api.v1.endpoints.system_logs import router as system_logs_router
from app.api.v1.endpoints.printing import router as printing_router

logger = logging.getLogger(__name__)
configure_logging()


class SPAStaticFiles(StaticFiles):
    """Serve the built SPA and fall back to index.html for client-side routes."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 404 and not path.startswith(("api/", "health")):
            return FileResponse(self.directory / "index.html")
        return response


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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop_event = asyncio.Event()
    listener_task = asyncio.create_task(listen_workflow_outbox(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        listener_task.cancel()
        await asyncio.gather(listener_task, return_exceptions=True)


app = FastAPI(title="Nekolinic API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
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
app.include_router(backgrounds_router, prefix="/api/v1")
app.include_router(workflow_router, prefix="/api/v1")
app.include_router(retail_orders_router, prefix="/api/v1")
app.include_router(icd_codes_router, prefix="/api/v1")
app.include_router(system_logs_router, prefix="/api/v1")
app.include_router(printing_router, prefix="/api/v1")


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


@app.get("/api/v1/system/health", tags=["system"])
def api_health_check() -> dict[str, str]:
    """Authenticated frontend-friendly health summary; safe to expose as read-only status."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return {"status": "degraded", "database": "unavailable", "version": app.version}
    return {"status": "ok", "database": "ok", "version": app.version}


@app.get("/api/v1/system/version", tags=["system"])
def version_information() -> dict[str, str | bool]:
    """Deployment hook for future release/update checks without coupling to GitHub APIs."""
    latest_version = os.getenv("NEKOLINIC_LATEST_VERSION", app.version)
    repository = "https://github.com/moeyukisako/reNekolinic"
    return {
        "current_version": app.version,
        "latest_version": latest_version,
        "update_available": latest_version != app.version,
        "repository": repository,
        "release_url": os.getenv("NEKOLINIC_RELEASE_URL", f"{repository}/releases"),
    }


# In production, `npm run build` creates frontend/dist and FastAPI can serve it.
# During development Vite remains the preferred server and proxies /api here.
frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
background_public = Path(__file__).resolve().parents[1] / "frontend" / "public" / "backgrounds"
purchase_attachment_public = Path(__file__).resolve().parents[1] / "frontend" / "public" / "purchase-attachments"
clinic_public = Path(__file__).resolve().parents[1] / "frontend" / "public" / "clinic"
background_public.mkdir(parents=True, exist_ok=True)
purchase_attachment_public.mkdir(parents=True, exist_ok=True)
clinic_public.mkdir(parents=True, exist_ok=True)
app.mount("/backgrounds", StaticFiles(directory=background_public), name="backgrounds")
app.mount("/purchase-attachments", StaticFiles(directory=purchase_attachment_public), name="purchase-attachments")
app.mount("/clinic", StaticFiles(directory=clinic_public), name="clinic")
if frontend_dist.is_dir():
    app.mount("/", SPAStaticFiles(directory=frontend_dist, html=True), name="frontend")
