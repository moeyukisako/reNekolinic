from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.auth_schemas import (
    PermissionCatalogResponse,
    UserCreateRequest,
    UserPermissionsUpdateRequest,
    UserResponse,
    UserStatusRequest,
)
from app.api.schemas.pagination_schemas import PageResponse
from app.application.auth import hash_password
from app.domain.access import (
    ASSIGNABLE_PERMISSIONS,
    PERM_USER_MANAGE,
    ROLE_PERMISSIONS,
    Role,
    effective_permissions,
)
from app.domain.exceptions import (
    DuplicateUsernameError,
    InvalidRequestError,
    ResourceNotFoundError,
)
from app.infrastructure.database.models import RefreshToken, User

router = APIRouter(prefix="/users", tags=["users"])


def _user_response(user: User) -> UserResponse:
    response = UserResponse.model_validate(user)
    response.permissions = sorted(
        effective_permissions(user.role, user.permission_overrides)
    )
    return response


def _normalized_override(role: str, permissions: list[str] | None) -> list[str] | None:
    if permissions is None:
        return None
    normalized = sorted(set(permissions))
    defaults = sorted(ROLE_PERMISSIONS[Role(role)] & ASSIGNABLE_PERMISSIONS)
    return None if normalized == defaults else normalized


@router.get("/permission-options", response_model=PermissionCatalogResponse)
def get_permission_options(
    _admin=Depends(require_permission(PERM_USER_MANAGE)),
) -> PermissionCatalogResponse:
    return PermissionCatalogResponse(
        permissions=sorted(ASSIGNABLE_PERMISSIONS),
        role_defaults={
            role.value: sorted(ROLE_PERMISSIONS[role] & ASSIGNABLE_PERMISSIONS)
            for role in (Role.DOC, Role.NURSE)
        },
    )


@router.get("", response_model=PageResponse[UserResponse])
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_USER_MANAGE)),
) -> PageResponse[UserResponse]:
    query = select(User).order_by(User.username)
    total = session.scalar(select(func.count()).select_from(User)) or 0
    users = session.scalars(
        query.offset((page - 1) * page_size).limit(page_size)
    ).all()
    return PageResponse(
        items=[_user_response(user) for user in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.patch("/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: UUID,
    payload: UserStatusRequest,
    session: Session = Depends(get_database_session),
    admin=Depends(require_permission(PERM_USER_MANAGE)),
) -> UserResponse:
    if user_id == admin.id and not payload.is_active:
        raise InvalidRequestError("An administrator cannot disable their own account.")
    user = session.get(User, user_id)
    if user is None:
        raise ResourceNotFoundError("User does not exist.")
    user.is_active = payload.is_active
    if not payload.is_active:
        session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(timezone.utc))
        )
    session.commit()
    session.refresh(user)
    return _user_response(user)


@router.patch("/{user_id}/permissions", response_model=UserResponse)
def update_user_permissions(
    user_id: UUID,
    payload: UserPermissionsUpdateRequest,
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_USER_MANAGE)),
) -> UserResponse:
    user = session.get(User, user_id)
    if user is None:
        raise ResourceNotFoundError("User does not exist.")
    if user.role == Role.ADMIN.value:
        raise InvalidRequestError("Administrator permissions cannot be changed.")
    user.permission_overrides = _normalized_override(user.role, payload.permissions)
    session.commit()
    session.refresh(user)
    return _user_response(user)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    session: Session = Depends(get_database_session),
    _admin=Depends(require_permission(PERM_USER_MANAGE)),
) -> UserResponse:
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        real_name=payload.real_name,
        role=payload.role,
        permission_overrides=_normalized_override(payload.role, payload.permissions),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        database_message = str(error.orig).lower()
        if "username" in database_message or "uq_users_username" in database_message:
            raise DuplicateUsernameError("Username already exists.") from error
        raise InvalidRequestError("User data violates a database constraint.") from error
    session.refresh(user)
    return _user_response(user)
