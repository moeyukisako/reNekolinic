"""Create or reset the local development administrator account."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.auth import hash_password
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_engine


USERNAME = "devadmin"
PASSWORD = "NekolinicDev123!"


def main() -> None:
    with Session(get_engine()) as session:
        user = session.scalar(select(User).where(User.username == USERNAME))
        if user is None:
            user = User(
                username=USERNAME,
                password_hash=hash_password(PASSWORD),
                real_name="Development Administrator",
                role="admin",
                is_active=True,
            )
            session.add(user)
        else:
            user.password_hash = hash_password(PASSWORD)
            user.role = "admin"
            user.is_active = True
            user.real_name = "Development Administrator"
        session.commit()
    print(f"Development account ready: {USERNAME} / {PASSWORD}")


if __name__ == "__main__":
    main()
