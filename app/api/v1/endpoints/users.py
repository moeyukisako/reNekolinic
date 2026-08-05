from uuid import UUID
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_admin
from app.api.schemas.auth_schemas import UserCreateRequest, UserResponse, UserStatusRequest
from app.application.auth import hash_password
from app.domain.exceptions import InvalidRequestError
from app.infrastructure.database.models import User

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserResponse])
def list_users(session: Session = Depends(get_database_session), admin=Depends(require_admin)) -> list[User]:
    return list(session.scalars(select(User).order_by(User.username)).all())


@router.patch("/{user_id}/status", response_model=UserResponse)
def update_user_status(user_id: UUID, payload: UserStatusRequest, request: Request, session: Session = Depends(get_database_session), admin=Depends(require_admin)) -> User:
    if str(user_id) == str(admin.id) and not payload.is_active:
        raise InvalidRequestError("An administrator cannot disable their own account.")
    user = session.get(User, user_id)
    if user is None:
        raise InvalidRequestError("User does not exist.")
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(admin.id)})
    session.execute(text("SELECT set_config('application.request_id', :request_id, true)"), {"request_id": str(request.state.request_id)})
    user.is_active = payload.is_active
    session.commit()
    session.refresh(user)
    return user


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(request: Request, payload: UserCreateRequest, session: Session = Depends(get_database_session), admin=Depends(require_admin)) -> User:
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(admin.id)})
    session.execute(text("SELECT set_config('application.request_id', :request_id, true)"), {"request_id": str(request.state.request_id)})
    user = User(username=payload.username, password_hash=hash_password(payload.password), real_name=payload.real_name, role=payload.role)
    session.add(user)
    try:
        session.commit()
    except Exception as error:
        session.rollback()
        raise InvalidRequestError("Username already exists or user data is invalid.") from error
    session.refresh(user)
    return user