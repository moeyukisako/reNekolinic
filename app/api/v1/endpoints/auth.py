from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_database_session
from app.api.schemas.auth_schemas import ChangePasswordRequest, LoginRequest, RefreshRequest, TokenResponse, UserResponse
from app.application.auth import create_access_token, create_refresh_token, decode_token, hash_password, verify_password
from app.domain.exceptions import AuthenticationRequiredError
from app.infrastructure.database.models import RefreshToken, User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=UserResponse)
def me(user=Depends(get_current_user)) -> User:
    return user


@router.post("/change-password", status_code=204)
def change_password(request: Request, payload: ChangePasswordRequest, session: Session = Depends(get_database_session), user=Depends(get_current_user)) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise AuthenticationRequiredError("Current password is invalid.")
    session.execute(text("SELECT set_config('application.current_operator_id', :operator_id, true)"), {"operator_id": str(user.id)})
    session.execute(text("SELECT set_config('application.request_id', :request_id, true)"), {"request_id": str(request.state.request_id)})
    user.password_hash = hash_password(payload.new_password)
    session.commit()


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, session: Session = Depends(get_database_session)) -> TokenResponse:
    user = session.scalar(select(User).where(User.username == payload.username, User.is_active.is_(True)))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AuthenticationRequiredError("Invalid username or password.")
    refresh, token_id, expires_at = create_refresh_token(user.id)
    session.add(RefreshToken(id=token_id, user_id=user.id, expires_at=expires_at))
    session.commit()
    return TokenResponse(access_token=create_access_token(user.id, user.role), refresh_token=refresh, user_id=user.id)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, session: Session = Depends(get_database_session)) -> TokenResponse:
    try:
        claims = decode_token(payload.refresh_token, "refresh")
        token_id = claims["jti"]
    except Exception as error:
        raise AuthenticationRequiredError("Invalid refresh token.") from error
    stored = session.get(RefreshToken, token_id)
    now = datetime.now(timezone.utc)
    if stored is None or stored.revoked_at is not None or stored.expires_at <= now:
        raise AuthenticationRequiredError("Refresh token is expired or revoked.")
    user = session.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AuthenticationRequiredError("User is inactive.")
    new_refresh, new_id, expires_at = create_refresh_token(user.id)
    stored.revoked_at = now
    session.add(RefreshToken(id=new_id, user_id=user.id, expires_at=expires_at))
    session.commit()
    return TokenResponse(access_token=create_access_token(user.id, user.role), refresh_token=new_refresh, user_id=user.id)