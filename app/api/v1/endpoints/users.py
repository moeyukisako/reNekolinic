from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_permission
from app.api.schemas.auth_schemas import UserCreateRequest, UserResponse, UserStatusRequest
from app.api.schemas.pagination_schemas import PageResponse
from app.application.auth import hash_password
from app.domain.exceptions import DuplicateUsernameError, InvalidRequestError, ResourceNotFoundError
from app.infrastructure.database.models import User
from app.domain.access import PERM_SYSTEM_CONFIG

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=PageResponse[UserResponse])
def list_users(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> PageResponse[UserResponse]:
    from sqlalchemy import func
    query = select(User).order_by(User.username)
    total = session.scalar(select(func.count()).select_from(User)) or 0
    return PageResponse(items=list(session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()), total=total, page=page, page_size=page_size)


@router.patch("/{user_id}/status", response_model=UserResponse)
def update_user_status(user_id: UUID, payload: UserStatusRequest, request: Request, session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> User:
    if str(user_id) == str(admin.id) and not payload.is_active:
        raise InvalidRequestError("An administrator cannot disable their own account.")
    user = session.get(User, user_id)
    if user is None:
        raise ResourceNotFoundError("User does not exist.")
    user.is_active = payload.is_active
    session.commit()
    session.refresh(user)
    return user


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(request: Request, payload: UserCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> User:
    user = User(username=payload.username, password_hash=hash_password(payload.password), real_name=payload.real_name, role=payload.role)
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if "username" in str(error.orig).lower() or "uq_users_username" in str(error.orig).lower():
            raise DuplicateUsernameError("Username already exists.") from error
        raise InvalidRequestError("User data violates a database constraint.") from error
    session.refresh(user)
    return user
