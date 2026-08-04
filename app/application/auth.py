from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import jwt

from app.shared.config import get_settings
from app.shared.ids import uuid7


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_access_token(user_id: UUID, role: str) -> str:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    return jwt.encode(
        {"sub": str(user_id), "role": role, "type": "access", "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(user_id: UUID) -> tuple[str, UUID, datetime]:
    now = datetime.now(timezone.utc)
    settings = get_settings()
    token_id = uuid7()
    expires_at = now + timedelta(days=settings.refresh_token_days)
    token = jwt.encode(
        {"sub": str(user_id), "jti": str(token_id), "type": "refresh", "iat": now, "exp": expires_at},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    return token, token_id, expires_at


def decode_token(token: str, expected_type: str) -> dict[str, object]:
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != expected_type or not payload.get("sub"):
        raise jwt.InvalidTokenError("invalid token type")
    return payload