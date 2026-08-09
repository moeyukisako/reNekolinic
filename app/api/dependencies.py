from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from app.application.auth import decode_token
from app.domain.exceptions import AuthenticationRequiredError, ConfigurationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.domain.access import has_permission
from app.domain.exceptions import PermissionDeniedError
from app.infrastructure.database.models import User
from app.infrastructure.database.session import SessionLocal


def get_database_session() -> Generator[Session, None, None]:
    try:
        with SessionLocal() as session:
            yield session
    except ValidationError as error:
        raise ConfigurationError("Database and authentication configuration is missing or invalid.") from error


bearer = HTTPBearer(auto_error=False)


def set_audit_context(session: Session, operator_id: UUID, request_id: UUID | None = None) -> None:
    """Set the transaction-local context consumed by database audit triggers."""
    session.execute(
        text("SELECT set_config('application.current_operator_id', :operator_id, true)"),
        {"operator_id": str(operator_id)},
    )
    if request_id is not None:
        session.execute(
            text("SELECT set_config('application.request_id', :request_id, true)"),
            {"request_id": str(request_id)},
        )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_database_session),
) -> User:
    if credentials is None:
        raise AuthenticationRequiredError("Bearer token is required.")
    try:
        claims = decode_token(credentials.credentials, "access")
        user_id = UUID(str(claims["sub"]))
    except Exception as error:
        raise AuthenticationRequiredError("Invalid access token.") from error
    user = session.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise AuthenticationRequiredError("User does not exist or is inactive.")
    set_audit_context(session, user.id, request.state.request_id)
    return user


def require_permission(permission: str):
    """Create a FastAPI dependency enforcing one explicit permission point."""
    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, permission, user.permission_overrides):
            raise PermissionDeniedError(f"Permission '{permission}' is required for this operation.")
        return user
    return dependency


def require_any_permission(*permissions: str):
    """Authorize a route when the current user has at least one permission point."""
    def dependency(user: User = Depends(get_current_user)) -> User:
        if not any(has_permission(user.role, permission, user.permission_overrides) for permission in permissions):
            raise PermissionDeniedError(f"One of permissions {permissions!r} is required for this operation.")
        return user
    return dependency
