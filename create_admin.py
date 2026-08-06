"""Create or reset the local development administrator account.

This script is intentionally idempotent and is scoped to the fixed development
account requested for this project. It reads DATABASE_URL from the repository
.env through the application's normal settings loader.

Usage (from the repository root)::

    python create_admin.py
"""

from app.application.auth import hash_password
from app.infrastructure.database.models import User, UserPreference
from app.infrastructure.database.session import SessionLocal
from sqlalchemy import select


USERNAME = "devadmin"
PASSWORD = "yukisaki39"
REAL_NAME = "Development Administrator"


def create_or_reset_admin() -> User:
    """Create ``devadmin`` or make the existing account an active admin."""
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == USERNAME))
        if user is None:
            user = User(
                username=USERNAME,
                password_hash=hash_password(PASSWORD),
                real_name=REAL_NAME,
                role="admin",
                is_active=True,
                permission_overrides=None,
            )
            session.add(user)
            session.flush()
            action = "created"
        else:
            user.password_hash = hash_password(PASSWORD)
            user.real_name = user.real_name or REAL_NAME
            user.role = "admin"
            user.is_active = True
            user.permission_overrides = None
            action = "reset"

        if session.get(UserPreference, user.id) is None:
            session.add(UserPreference(user_id=user.id))
        session.commit()
        print(f"{action} admin account: {user.username} ({user.id})")
        return user


if __name__ == "__main__":
    create_or_reset_admin()
