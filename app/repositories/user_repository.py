"""REQ-001/002/011/017/018: user accounts (registration, login lookup,
admin activate/deactivate). Validation itself lives in auth_service;
this module only persists what auth_service has already approved."""
from sqlalchemy.orm import Session

from app.models.models import User
from app.services.auth_service import hash_password, is_email_available, is_strong_password


class EmailAlreadyRegisteredError(Exception):
    pass


class WeakPasswordError(Exception):
    pass


def create_user(session: Session, *, email: str, password: str, name: str, role: str) -> User:
    existing = {row[0] for row in session.query(User.email).all()}
    if not is_email_available(email, existing):
        raise EmailAlreadyRegisteredError(f"{email} is already registered")

    if not is_strong_password(password):
        raise WeakPasswordError("password needs at least 8 characters, one letter and one digit")

    digest, salt = hash_password(password)
    user = User(
        email=email.strip().lower(),
        password_hash=digest.hex(),
        password_salt=salt.hex(),
        name=name,
        role=role,
        is_active=True,
    )
    session.add(user)
    session.commit()
    return user


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.query(User).filter(User.email == email.strip().lower()).one_or_none()


def set_user_active(session: Session, user_id: int, is_active: bool) -> User:
    """REQ-017/018: BR-010 -- flips login access, keeps all history."""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError(f"no user with id {user_id}")
    user.is_active = is_active
    session.commit()
    return user
