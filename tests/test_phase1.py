from datetime import datetime, timezone

import jwt

from app.application.auth import create_access_token, create_refresh_token, hash_password, verify_password
from app.shared.config import get_settings
from app.shared.ids import uuid7


def test_uuid7_has_expected_version_and_variant():
    identifier = uuid7()
    assert identifier.version == 7
    assert identifier.variant == "specified in RFC 4122"


def test_uuid7_is_time_ordered_for_sequential_calls():
    first = uuid7()
    second = uuid7()
    assert first.int < second.int or first.time == second.time


def test_bcrypt_password_hash_is_salted_and_verifiable():
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")
    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert not verify_password("wrong password", first)


def test_access_token_expires_in_thirty_minutes(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.setenv("JWT_SECRET", "test-secret-at-least-32-characters")
    get_settings.cache_clear()
    user_id = uuid7()
    token = create_access_token(user_id, "admin")
    claims = jwt.decode(token, "test-secret-at-least-32-characters", algorithms=["HS256"])
    assert claims["sub"] == str(user_id)
    assert claims["type"] == "access"
    assert claims["exp"] - claims["iat"] == 30 * 60


def test_refresh_token_uses_uuid7_jti(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused")
    monkeypatch.setenv("JWT_SECRET", "test-secret-at-least-32-characters")
    get_settings.cache_clear()
    token, token_id, expires_at = create_refresh_token(uuid7())
    claims = jwt.decode(token, "test-secret-at-least-32-characters", algorithms=["HS256"])
    assert token_id.version == 7
    assert claims["jti"] == str(token_id)
    assert expires_at > datetime.now(timezone.utc)
