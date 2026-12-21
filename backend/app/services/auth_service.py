from sqlalchemy.orm import Session

from app.models.user import User
from app.core.security import hash_password, verify_password


def get_user_by_email(db: Session, email: str):
    normalized_email = email.strip().lower()

    return (
        db.query(User)
        .filter(User.email == normalized_email)
        .first()
    )


def create_user(db: Session, email: str, password: str) -> User:
    normalized_email = email.strip().lower()

    user = User(
        email=normalized_email,
        hashed_password=hash_password(password),
        is_active=True,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


def authenticate_user(db: Session, email: str, password: str):
    user = get_user_by_email(db, email)

    if not user:
        return None

    if not user.is_active:
        return None

    # GitHub OAuth users may have no password.
    if not user.hashed_password:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    return user