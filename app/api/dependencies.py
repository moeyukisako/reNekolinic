from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from app.application.auth import decode_token
from app.domain.exceptions import AuthenticationRequiredError, ConfigurationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.access import Role
from app.domain.exceptions import OperatorNotFoundError, PermissionDeniedError
from app.infrastructure.database.models import User
from app.infrastructure.database.session import SessionLocal


def get_database_session() -> Generator[Session, None, None]:
    try:
        with SessionLocal() as session:
            yield session
    except ValidationError as error:
        raise ConfigurationError("Database and authentication configuration is missing or invalid.") from error


bearer = HTTPBearer(auto_error=False)


def get_current_user(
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
    return user


def get_current_operator(
    x_operator_id: UUID = Header(...),
    session: Session = Depends(get_database_session),
) -> User:
    operator = session.scalar(select(User).where(User.id == x_operator_id, User.is_active.is_(True)))
    if operator is None:
        raise OperatorNotFoundError("The operator does not exist or is inactive.")
    try:
        role = Role(operator.role)
    except ValueError as error:
        raise PermissionDeniedError("The operator has an invalid role.") from error
    if role not in {Role.NURSE, Role.ADMIN}:
        raise PermissionDeniedError("Only nurses and administrators may dispense prescriptions.")
    return operator


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.ADMIN.value:
        raise PermissionDeniedError("Only administrators may perform this operation.")
    return user


def require_nurse_or_admin(user: User = Depends(get_current_user)) -> User:
    if user.role not in {Role.NURSE.value, Role.ADMIN.value}:
        raise PermissionDeniedError("Only nurses and administrators may perform this operation.")
    return user