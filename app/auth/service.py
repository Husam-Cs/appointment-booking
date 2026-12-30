"""REQ-002 login: looks up the account, applies the same BR-010 active
check as everywhere else, and issues a token on success."""
from sqlalchemy.orm import Session

from app.auth.jwt import create_access_token
from app.repositories.user_repository import get_user_by_email
from app.services.auth_service import authenticate


class InvalidCredentialsError(Exception):
    pass


def login(session: Session, email: str, password: str) -> str:
    user = get_user_by_email(session, email)
    if user is None:
        raise InvalidCredentialsError("invalid email or password")

    ok = authenticate(
        password,
        bytes.fromhex(user.password_hash),
        bytes.fromhex(user.password_salt),
        user.is_active,
    )
    if not ok:
        raise InvalidCredentialsError("invalid email or password")

    return create_access_token(user.id, user.role)
